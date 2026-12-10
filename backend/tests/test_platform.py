import io
import os

from app.services import rate_limit
from app.services.insights import column_stats


def test_healthz(client):
    r = client.get('/healthz')
    assert r.status_code == 200 and r.json == {'status': 'ok'}


def test_security_headers(client):
    r = client.get('/healthz')
    assert r.headers['X-Content-Type-Options'] == 'nosniff'
    assert r.headers['X-Frame-Options'] == 'SAMEORIGIN'


def test_pages_require_login(client):
    assert client.get('/datasets').status_code == 302
    assert client.post('/api/insights', json={}).status_code == 401


def test_rate_limiter_blocks_then_recovers():
    rate_limit.reset()
    assert [rate_limit.check('t', 'k', 2, 60)[0] for _ in range(3)] == [True, True, False]
    assert rate_limit.check('t', 'other', 2, 60)[0] is True


def test_login_is_rate_limited(client):
    codes = [client.post('/login', json={'email': 'x@y.com', 'password': 'nope'}).status_code
             for _ in range(22)]
    assert codes[0] == 401 and codes[-1] == 429


def test_column_stats_numbers_and_text():
    stats = column_stats(['city', 'n'], [['a', 1], ['a', 3], ['b', None]])
    assert stats[0]['type'] == 'text' and stats[0]['top'][0] == ('a', 2)
    assert stats[1]['type'] == 'number' and stats[1]['mean'] == 2 and stats[1]['nulls'] == 1


def test_insights_endpoint_without_ai_key(auth):
    r = auth.post('/api/insights', json={'question': 'q', 'columns': ['n'],
                                         'rows': [[1], [5], [9]]})
    assert r.status_code == 200
    body = r.json
    assert body['success'] and not body['ai']
    assert any('ranges 1 to 9' in f for f in body['findings'])


def test_insights_rejects_bad_payload(auth):
    assert auth.post('/api/insights', json={'columns': 'x'}).status_code == 400


CSV = b'Name,Age,Score\nAda,36,9.5\nLin,41,7.25\nSam,29,\n'


def _upload(c, data=CSV, name='People List.csv'):
    return c.post('/api/datasets', data={'file': (io.BytesIO(data), name)},
                  content_type='multipart/form-data')


def test_csv_upload_creates_queryable_table(auth):
    r = _upload(auth)
    assert r.status_code == 200, r.json
    assert r.json['table'] == 'people_list' and r.json['row_count'] == 3
    assert dict(r.json['columns']) == {'name': 'TEXT', 'age': 'INTEGER', 'score': 'REAL'}

    listing = auth.get('/api/datasets').json
    assert listing['datasets'][0]['table'] == 'people_list'

    # The new connection is active, so the demo engine can query it.
    r = auth.post('/api/query', json={'question': 'show 5 rows from people_list',
                                      'demo': True})
    assert r.status_code == 200 and r.json['row_count'] == 3


def test_upload_validation(auth):
    assert _upload(auth, b'a,b\n', 'x.csv').status_code == 400
    assert _upload(auth, b'a', 'x.txt').status_code == 400
    assert auth.post('/api/datasets', data={}).status_code == 400


def test_delete_dataset(auth):
    _upload(auth)
    assert auth.delete('/api/datasets/people_list').status_code == 200
    assert auth.delete('/api/datasets/people_list').status_code == 404


def test_datasets_are_private_per_user(app):
    a, b = app.test_client(), app.test_client()
    for c, n in ((a, 'alice1'), (b, 'bobby1')):
        c.post('/register', json={'username': n, 'email': n + '@example.com',
                                  'password': 'Demo@1234'})
    _upload(a)
    assert b.get('/api/datasets').json['datasets'] == []


def test_sqlite_path_policy_in_production(auth, monkeypatch, app):
    monkeypatch.setenv('FLASK_ENV', 'production')
    monkeypatch.delenv('ALLOW_ANY_SQLITE', raising=False)
    own_db = os.path.join(app.instance_path, 'app.db')
    r = auth.post('/api/connections', json={'name': 'steal', 'db_type': 'sqlite',
                                            'database': own_db})
    assert r.status_code == 400 and 'limited' in r.json['message']


def test_private_host_blocked_in_production(auth, monkeypatch):
    monkeypatch.setenv('FLASK_ENV', 'production')
    r = auth.post('/api/connections/test', json={
        'name': 'x', 'db_type': 'postgresql', 'host': '127.0.0.1', 'port': 5432,
        'database': 'd', 'username': 'u', 'password': 'p'})
    assert r.status_code == 400 and 'private' in r.json['message']
