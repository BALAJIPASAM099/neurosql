from flask import Blueprint, jsonify, render_template
from flask_login import current_user, login_required

from app import db
from app.models import DatabaseConnection
from app.routes.datasets import _reindex
from app.services.audit_service import log_action
from app.services.db_connector import disconnect_database
from app.services.practice_service import (LABS, TOPIC_SUMMARY, connection_name,
                                           describe_labs, ensure_lab)
from app.services.rate_limit import rate_limit
from app.services.schema_rag import drop_schema_index

practice_bp = Blueprint('practice', __name__)


@practice_bp.route('/practice')
@login_required
def practice_page():
    return render_template('practice/index.html', topic_summary=TOPIC_SUMMARY)


@practice_bp.route('/api/practice', methods=['GET'])
@login_required
def list_labs():
    return jsonify({'labs': describe_labs(current_user)})


def _activate(conn):
    DatabaseConnection.query.filter_by(user_id=current_user.id).update({'is_active': False})
    conn.is_active = True
    db.session.commit()


@practice_bp.route('/api/practice/<key>/add', methods=['POST'])
@login_required
@rate_limit('practice', 20, 60)
def add_lab(key):
    if key not in LABS:
        return jsonify({'success': False, 'message': 'Unknown practice lab.'}), 404
    conn = ensure_lab(current_user, key)
    _activate(conn)
    _reindex(conn)
    log_action(current_user.id, 'PRACTICE_LAB_ADDED', key)
    return jsonify({'success': True, 'connection_id': conn.id})


@practice_bp.route('/api/practice/<key>/reset', methods=['POST'])
@login_required
@rate_limit('practice', 20, 60)
def reset_lab(key):
    if key not in LABS:
        return jsonify({'success': False, 'message': 'Unknown practice lab.'}), 404
    existing = DatabaseConnection.query.filter_by(
        user_id=current_user.id, name=connection_name(key)).first()
    if existing:                       # release the file before rebuilding it
        disconnect_database(existing.id)
        drop_schema_index(existing.id)
    conn = ensure_lab(current_user, key, reset=True)
    _activate(conn)
    _reindex(conn)
    log_action(current_user.id, 'PRACTICE_LAB_RESET', key)
    return jsonify({'success': True, 'connection_id': conn.id})
