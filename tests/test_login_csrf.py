def test_login_csrf(app):
    c = app.test_client()
    credentials = {'username': 'admin', 'password': 'password-test'}
    assert c.post('/login', data=credentials).status_code == 400
    assert c.get('/login').status_code == 200
    with c.session_transaction() as session:
        token = session['_csrf']
    assert c.post('/login', data={**credentials, '_csrf': 'wrong'}).status_code == 400
    assert c.post('/login', data={**credentials, '_csrf': token}).status_code == 302
    with c.session_transaction() as session:
        assert session.get('uid')
