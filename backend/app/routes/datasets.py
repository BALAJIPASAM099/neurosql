from flask import Blueprint, jsonify, render_template, request
from flask_login import current_user, login_required

from app import db
from app.services.audit_service import log_action
from app.services.dataset_service import (DatasetError, drop_dataset,
                                          ensure_dataset_connection,
                                          import_dataset, list_datasets)
from app.services.db_connector import extract_schema, resolve_engine
from app.services.rate_limit import rate_limit
from app.services.schema_rag import build_schema_index

datasets_bp = Blueprint('datasets', __name__)

MAX_UPLOAD_BYTES = 5 * 1024 * 1024


def _reindex(conn):
    """Refresh the schema + RAG index after the set of tables changed."""
    engine = resolve_engine(conn)
    if engine is None:
        return
    schema = extract_schema(conn.id, engine=engine)
    if 'error' not in schema:
        build_schema_index(conn.id, schema)


@datasets_bp.route('/datasets')
@login_required
def datasets_page():
    return render_template('datasets/index.html')


@datasets_bp.route('/api/datasets', methods=['GET'])
@login_required
def get_datasets():
    conn = ensure_dataset_connection(current_user)
    return jsonify({'connection_id': conn.id,
                    'datasets': list_datasets(current_user)})


@datasets_bp.route('/api/datasets', methods=['POST'])
@login_required
@rate_limit('upload', 10, 60)
def upload_dataset():
    file = request.files.get('file')
    if file is None or not file.filename:
        return jsonify({'success': False, 'message': 'Choose a file to upload.'}), 400
    payload = file.read()
    if len(payload) > MAX_UPLOAD_BYTES:
        return jsonify({'success': False,
                        'message': 'That file is larger than 5 MB.'}), 413
    try:
        info = import_dataset(current_user, file.filename, payload,
                              request.form.get('name'))
    except DatasetError as e:
        return jsonify({'success': False, 'message': str(e)}), 400

    from app.models import DatabaseConnection
    conn = db.session.get(DatabaseConnection, info['connection_id'])
    # Make the uploaded data the thing the Query page talks to next.
    DatabaseConnection.query.filter_by(user_id=current_user.id)\
        .update({'is_active': False})
    conn.is_active = True
    db.session.commit()
    _reindex(conn)
    log_action(current_user.id, 'DATASET_UPLOADED',
               f'{info["table"]} ({info["row_count"]} rows)')
    return jsonify({'success': True, **info})


@datasets_bp.route('/api/datasets/<table>', methods=['DELETE'])
@login_required
def delete_dataset(table):
    if not drop_dataset(current_user, table):
        return jsonify({'success': False, 'message': 'Dataset not found.'}), 404
    conn = ensure_dataset_connection(current_user)
    _reindex(conn)
    log_action(current_user.id, 'DATASET_DELETED', table)
    return jsonify({'success': True})
