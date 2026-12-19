from uuid import UUID
import pytest
from app.auth.security import verify_password
from app.models.user import User


def auth(token_for, role):
    return {'Authorization': 'Bearer ' + token_for(role)}


@pytest.mark.parametrize('role', ['student', 'ta', 'instructor'])
def test_non_admin_rejected(client, token_for, users, role):
    headers = auth(token_for, role)
    uid = users['student'].id
    for method, path, body in [('get', '/admin/users', None), ('post', '/admin/users', {}),
                              ('post', f'/admin/users/{uid}/password', {}),
                              ('patch', f'/admin/users/{uid}/status', {'is_active': False})]:
        result = getattr(client, method)(path, headers=headers, **({'json': body} if body is not None else {}))
        assert result.status_code == 403


def test_create_search_and_validation(client, token_for, db_session):
    headers = auth(token_for, 'admin')
    body = dict(name='New TA', email='new-ta@example.test', role='TA', password='long-password-123')
    result = client.post('/admin/users', headers=headers, json=body)
    assert result.status_code == 201, result.text
    assert 'password' not in result.text
    user = db_session.get(User, UUID(result.json()['id']))
    assert verify_password(body['password'], user.password_hash)
    assert client.post('/admin/users', headers=headers, json=body).status_code == 409
    page = client.get('/admin/users?q=New&role=TA&limit=1', headers=headers)
    assert page.status_code == 200
    assert page.json()['total'] == 1
    assert page.json()['items'][0]['id'] == str(user.id)
    assert page.headers['cache-control'] == 'no-store'
    assert client.get('/admin/users?limit=101', headers=headers).status_code == 422
    invalid = client.post('/admin/users', headers=headers, json={**body, 'password': 'tinySecret!'})
    assert invalid.status_code == 422 and 'tinySecret!' not in invalid.text


def test_reset_and_disable_revoke_sessions(client, token_for, users):
    admin = auth(token_for, 'admin')
    student = auth(token_for, 'student')
    uid = users['student'].id
    assert client.post(f'/admin/users/{uid}/password', headers=admin, json={'password':'replacement-password-123'}).status_code == 204
    assert client.get('/auth/me', headers=student).status_code == 401
    login = client.post('/auth/login', json={'email':users['student'].email,'password':'replacement-password-123'})
    assert login.status_code == 200
    refreshed = {'Authorization':'Bearer '+login.json()['access_token']}
    assert client.patch(f'/admin/users/{uid}/status', headers=admin, json={'is_active':False}).status_code == 200
    assert client.get('/auth/me', headers=refreshed).status_code == 401
    assert client.patch(f'/admin/users/{uid}/status', headers=admin, json={'is_active':True}).status_code == 200
    assert client.get('/auth/me', headers=refreshed).status_code == 401


def test_admin_lockout_protection(client, token_for, users):
    headers = auth(token_for, 'admin')
    uid = users['admin'].id
    assert client.patch(f'/admin/users/{uid}/status', headers=headers, json={'is_active':False}).status_code == 409
    assert client.post(f'/admin/users/{uid}/password', headers=headers, json={'password':'replacement-password-123'}).status_code == 409
