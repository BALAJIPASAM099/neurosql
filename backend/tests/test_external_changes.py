import sqlite3

from app.routes import query as query_routes


def test_changes_made_outside_the_app_are_seen(auth, monkeypatch):
    """Edit the database file directly, as Workbench would a server database."""
    auth.post('/api/practice/hr/add')
    auth.post('/api/practice/hr/reset')
    path = [c for c in auth.get('/api/connections').json if 'HR' in c['name']][0]['database']

    seen = []

    def fake_generate(question, schema_context, *args, **kwargs):
        seen.append(schema_context)
        return {'success': True, 'sql': 'SELECT dept_name FROM departments WHERE dept_id = 1',
                'model_used': 'fake'}

    monkeypatch.setattr(query_routes, 'is_configured', lambda: True)
    monkeypatch.setattr(query_routes, 'generate_sql', fake_generate)
    monkeypatch.setattr(query_routes, 'validate_and_correct_sql', lambda *a, **k: {'success': False})
    monkeypatch.setattr(query_routes, 'optimize_sql', lambda *a, **k: {'success': False})
    monkeypatch.setattr(query_routes, 'explain_sql', lambda *a, **k: {'summary': ''})

    ask = lambda: auth.post('/api/query', json={'question': 'department one badge numbers'}).json
    assert ask()['rows'] == [['Engineering']]

    con = sqlite3.connect(path)
    con.execute("UPDATE departments SET dept_name = 'Platform' WHERE dept_id = 1")
    con.execute('CREATE TABLE badge_numbers (department INTEGER, badge TEXT)')
    con.commit()
    con.close()

    assert ask()['rows'] == [['Platform']]       # new data
    assert 'badge_numbers' in seen[-1]           # new table reaches the AI
