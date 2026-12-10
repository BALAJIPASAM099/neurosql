import sqlite3

from app.services.practice_service import LABS

# One query per lab exercising a harder topic, with the minimum rows expected.
CHECKS = {
    'hr': ("WITH RECURSIVE chain(emp_id, lvl) AS (SELECT emp_id, 0 FROM employees WHERE manager_id IS NULL "
           "UNION ALL SELECT e.emp_id, lvl+1 FROM employees e JOIN chain c ON e.manager_id=c.emp_id) "
           "SELECT * FROM chain", 30),
    'university': ("SELECT student_id, RANK() OVER (ORDER BY gpa DESC) FROM students WHERE gpa IS NOT NULL", 50),
    'movies': ("SELECT m.title FROM movies m LEFT JOIN reviews r ON r.movie_id=m.movie_id "
               "WHERE r.review_id IS NULL", 1),
    'bank': ("SELECT txn_date, SUM(amount) OVER (ORDER BY txn_date ROWS UNBOUNDED PRECEDING) "
             "FROM transactions WHERE account_id=1", 5),
}


def _lab_path(client, fragment):
    return [c for c in client.get('/api/connections').json if fragment in c['name']][0]['database']


def test_labs_listed_and_not_added_by_default(auth):
    labs = auth.get('/api/practice').json['labs']
    assert {l['key'] for l in labs} == set(LABS)
    assert all(not l['added'] for l in labs)
    assert all(len(l['topics']) >= 14 for l in labs)


def test_each_lab_builds_and_supports_advanced_sql(auth):
    for key, (sql, minimum) in CHECKS.items():
        r = auth.post(f'/api/practice/{key}/add')
        assert r.status_code == 200 and r.json['success'], r.json
        lab = [l for l in auth.get('/api/practice').json['labs'] if l['key'] == key][0]
        assert lab['added'] and sum(t['rows'] for t in lab['tables']) > 100
        con = sqlite3.connect(_lab_path(auth, LABS[key]['title']))
        assert len(con.execute(sql).fetchall()) >= minimum
        con.close()


def test_reset_restores_original_data(auth):
    auth.post('/api/practice/hr/add')
    path = _lab_path(auth, 'HR')
    con = sqlite3.connect(path)
    con.execute('DELETE FROM employees')
    con.commit()
    con.close()
    assert auth.post('/api/practice/hr/reset').json['success']
    con = sqlite3.connect(path)
    assert con.execute('SELECT COUNT(*) FROM employees').fetchone()[0] > 30
    con.close()


def test_unknown_lab_and_per_user_privacy(app):
    a, b = app.test_client(), app.test_client()
    for c, n in ((a, 'pracA1'), (b, 'pracB1')):
        c.post('/register', json={'username': n, 'email': n + '@example.com', 'password': 'Demo@1234'})
    assert a.post('/api/practice/nope/add').status_code == 404
    a.post('/api/practice/bank/add')
    assert not [l for l in b.get('/api/practice').json['labs'] if l['key'] == 'bank'][0]['added']
    assert _lab_path(a, 'Banking') != (b.post('/api/practice/bank/add') and _lab_path(b, 'Banking'))


def test_lab_connection_allowed_by_production_policy(auth, monkeypatch):
    auth.post('/api/practice/hr/add')
    path = _lab_path(auth, 'HR')
    monkeypatch.setenv('FLASK_ENV', 'production')
    r = auth.post('/api/connections/test', json={'name': 'x', 'db_type': 'sqlite', 'database': path})
    assert r.status_code == 200


def test_lab_text_filters_ignore_case(auth):
    auth.post('/api/practice/bank/add')
    auth.post('/api/practice/bank/reset')
    con = sqlite3.connect(_lab_path(auth, 'Banking'))
    n = con.execute("SELECT COUNT(*) FROM transactions WHERE txn_type = 'debit'").fetchone()[0]
    con.close()
    assert n > 100
