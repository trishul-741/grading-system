from sqlalchemy import select
from app.models.user import User
from app.auth.security import verify_password


def test_registration_hashes_password_and_supports_revocable_login(raw_client, db_session):
    payload = dict(name="New Student", email="NEW@example.test", password="a unique long passphrase")
    response = raw_client.post("/auth/register", json=payload)
    assert response.status_code == 201
    assert response.json()["role"] == "STUDENT"
    assert "password" not in response.text
    user = db_session.scalar(select(User).where(User.email == "new@example.test"))
    assert user.password_hash.startswith("$argon2id$")
    assert verify_password(payload["password"], user.password_hash)
    login = raw_client.post("/auth/login", json={k: payload[k] for k in ("email", "password")})
    assert login.status_code == 200
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    assert raw_client.get("/auth/me", headers=headers).status_code == 200
    assert raw_client.post("/auth/logout", headers=headers).status_code == 204
    assert raw_client.get("/auth/me", headers=headers).status_code == 401
    assert raw_client.post("/auth/register", json=payload).status_code == 409


def test_registration_rejects_privilege_escalation_and_weak_password(raw_client):
    payload = dict(name="New Student", email="new@example.test", password="a unique long passphrase")
    assert raw_client.post("/auth/register", json={**payload, "role": "ADMIN"}).status_code == 422
    response = raw_client.post("/auth/register", json={**payload, "password": "xyZ9!"})
    assert response.status_code == 422
    assert "xyZ9!" not in response.text
