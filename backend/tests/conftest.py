import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

_tmp = tempfile.mkdtemp(prefix='neurosql-test-')
os.environ['DATABASE_URL'] = f'sqlite:///{_tmp}/app.db'
os.environ['SECRET_KEY'] = 'test-secret'
os.environ['GEMINI_API_KEY'] = ''
os.environ['FLASK_ENV'] = 'development'


@pytest.fixture(scope='session')
def app():
    from app import create_app
    application = create_app()
    application.config['TESTING'] = True
    application.instance_path = _tmp
    return application


@pytest.fixture()
def client(app):
    from app.services import rate_limit
    rate_limit.reset()
    return app.test_client()


@pytest.fixture()
def auth(client):
    """A client signed in as a fresh user."""
    import uuid
    name = 'u' + uuid.uuid4().hex[:8]
    r = client.post('/register', json={'username': name, 'email': f'{name}@example.com',
                                       'password': 'Demo@1234'})
    assert r.status_code == 200, r.get_data(as_text=True)
    return client
