import os

from flask import Flask, jsonify, request
from flask_bcrypt import Bcrypt
from flask_cors import CORS
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from dotenv import load_dotenv
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

load_dotenv()

db = SQLAlchemy()
login_manager = LoginManager()
bcrypt = Bcrypt()

BASE_DIR = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))
FRONTEND_DIR = os.path.normpath(os.path.join(BASE_DIR, '..', 'frontend'))


def create_app():
    app = Flask(
        __name__,
        template_folder=os.path.join(FRONTEND_DIR, 'templates'),
        static_folder=os.path.join(FRONTEND_DIR, 'static'),
        instance_path=os.path.join(BASE_DIR, 'instance'),
    )

    production = os.getenv('FLASK_ENV', '').lower() == 'production'
    secret = os.getenv('SECRET_KEY')
    if production and (not secret or secret in ('dev-secret-key',
                                                'your_secret_key_here')):
        raise RuntimeError('SECRET_KEY must be set to a long random value '
                           'when FLASK_ENV=production.')
    app.config['SECRET_KEY'] = secret or 'dev-secret-key'
    app.config['SQLALCHEMY_DATABASE_URI'] = _database_url()
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {'pool_pre_ping': True,
                                               'pool_recycle': 1800}
    app.config['JSON_SORT_KEYS'] = False
    app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
    app.config['SESSION_COOKIE_SECURE'] = production
    app.config['REMEMBER_COOKIE_HTTPONLY'] = True
    app.config['REMEMBER_COOKIE_SAMESITE'] = 'Lax'
    app.config['REMEMBER_COOKIE_SECURE'] = production

    if os.getenv('TRUST_PROXY', '1' if production else '0') == '1':
        # Render / Railway / Fly terminate TLS in front of us.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    os.makedirs(app.instance_path, exist_ok=True)

    # Cookies are the auth mechanism here, so cross-origin requests must not be
    # able to ride along with them.
    CORS(app, supports_credentials=False)
    db.init_app(app)
    bcrypt.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'

    @login_manager.unauthorized_handler
    def unauthorized():
        # XHR callers used to get a login *page* with a 200, so `await
        # res.json()` blew up with a JSON parse error instead of showing
        # "session expired".
        if _wants_json():
            return jsonify({'success': False,
                            'message': 'Your session has expired. Please sign in again.',
                            'login_required': True}), 401
        from flask import redirect, url_for
        return redirect(url_for('auth.login'))

    from app.routes.auth               import auth_bp
    from app.routes.dashboard          import dashboard_bp
    from app.routes.database           import database_bp
    from app.routes.query              import query_bp
    from app.routes.history            import history_bp
    from app.routes.export             import export_bp
    from app.routes.saved_queries      import saved_queries_bp
    from app.routes.bookmarks          import bookmarks_bp
    from app.routes.settings           import settings_bp
    from app.routes.shared_connections import shared_connections_bp
    from app.routes.tags               import tags_bp
    from app.routes.datasets           import datasets_bp
    from app.routes.practice           import practice_bp

    for blueprint in (auth_bp, dashboard_bp, database_bp, query_bp, history_bp,
                      export_bp, saved_queries_bp, bookmarks_bp, settings_bp,
                      shared_connections_bp, tags_bp, datasets_bp,
                      practice_bp):
        app.register_blueprint(blueprint)

    _register_error_handlers(app)
    _register_platform_routes(app)

    with app.app_context():
        # NB: `import app.models` would rebind the local name `app` to the
        # package and this function would return the module instead of the
        # Flask instance.
        from app import models  # noqa: F401  (ensure every table is registered)
        db.create_all()

        # Ship a self-contained SQLite sample so a fresh install has something
        # to query without a MySQL/PostgreSQL server on hand.
        from app.services.sample_data import ensure_sample_database
        try:
            ensure_sample_database()
            from app.services.sample_data import repair_sample_paths
            repair_sample_paths()
        except Exception:
            app.logger.exception('Could not build the sample database')

    return app


def _database_url() -> str:
    url = os.getenv('DATABASE_URL', 'sqlite:///neurosql.db')
    # Render / Heroku hand out postgres:// URLs; SQLAlchemy 2 wants postgresql://.
    if url.startswith('postgres://'):
        url = 'postgresql://' + url[len('postgres://'):]
    return url


def _register_platform_routes(app: Flask):
    @app.get('/healthz')
    def healthz():
        """Liveness + DB check for the hosting platform's health probe."""
        try:
            db.session.execute(db.text('SELECT 1'))
            return jsonify({'status': 'ok'})
        except Exception:
            app.logger.exception('Health check failed')
            return jsonify({'status': 'error'}), 503

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
        resp.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
        resp.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        resp.headers.setdefault('Permissions-Policy',
                                'camera=(), microphone=(), geolocation=()')
        if request.is_secure:
            resp.headers.setdefault('Strict-Transport-Security',
                                    'max-age=31536000; includeSubDomains')
        return resp


def _wants_json() -> bool:
    return (request.path.startswith('/api/')
            or request.is_json
            or request.accept_mimetypes.best == 'application/json')


def _register_error_handlers(app: Flask):
    @app.errorhandler(HTTPException)
    def handle_http_exception(e: HTTPException):
        if _wants_json():
            return jsonify({'success': False,
                            'message': e.description,
                            'error': e.name}), e.code
        return e

    @app.errorhandler(Exception)
    def handle_unexpected(e: Exception):
        # Roll back so a failed request cannot poison the next one's session.
        db.session.rollback()
        app.logger.exception('Unhandled error on %s', request.path)
        if _wants_json():
            return jsonify({'success': False,
                            'message': 'Something went wrong on the server.',
                            'error': e.__class__.__name__}), 500
        raise e
