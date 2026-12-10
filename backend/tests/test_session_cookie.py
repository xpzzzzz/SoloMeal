import time

from app.models.identity import AuthSession
from app.services.identity import digest_token
from sqlalchemy import func, select

WEB = {"X-SoloMeal-Client": "web"}
CREDENTIALS = {"username": "cookie_user", "password": "a-strong-test-password"}


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def web_login(client, credentials=CREDENTIALS):
    assert client.post("/api/v1/auth/register", json=credentials).status_code == 201
    response = client.post("/api/v1/auth/login", json=credentials, headers=WEB)
    assert response.status_code == 200
    return response


def session_count(client):
    with client.app.state.sessions() as db:
        return db.scalar(select(func.count()).select_from(AuthSession))


def test_web_login_sets_a_scoped_http_only_cookie(client):
    response = web_login(client)
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("solomeal_session=" + response.json()["access_token"] + ";")
    assert "HttpOnly" in cookie
    assert "Path=/api/v1/auth" in cookie
    assert "SameSite=strict" in cookie
    assert f"Max-Age={client.app.state.settings.session_ttl_seconds}" in cookie
    assert "Secure" not in cookie


def test_secure_cookie_setting(client):
    client.app.state.settings.session_cookie_secure = True
    assert "Secure" in web_login(client).headers["set-cookie"]


def test_login_without_the_web_header_sets_no_cookie(client):
    assert client.post("/api/v1/auth/register", json=CREDENTIALS).status_code == 201
    response = client.post("/api/v1/auth/login", json=CREDENTIALS)
    assert response.status_code == 200
    assert "set-cookie" not in response.headers


def test_refresh_mints_a_new_token_without_extending_the_session(client):
    login = web_login(client).json()
    response = client.post("/api/v1/auth/refresh", headers=WEB)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    refreshed = response.json()
    assert refreshed["access_token"] != login["access_token"]
    assert refreshed["expires_at"] == login["expires_at"]
    assert client.get("/api/v1/me", headers=auth(refreshed["access_token"])).status_code == 200


def test_refresh_requires_the_web_header_and_a_cookie(client):
    web_login(client)
    response = client.post("/api/v1/auth/refresh")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "WEB_CLIENT_REQUIRED"
    client.cookies.clear()
    response = client.post("/api/v1/auth/refresh", headers=WEB)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_business_endpoints_ignore_the_cookie(client):
    token = web_login(client).json()["access_token"]
    cookie = {"Cookie": f"solomeal_session={token}"}
    assert client.get("/api/v1/me", headers=cookie).status_code == 401
    assert client.get("/api/v1/inventory", headers=cookie).status_code == 401


def test_expired_cookie_session_cannot_refresh(client):
    web_login(client)
    with client.app.state.sessions() as db:
        db.scalar(select(AuthSession)).expires_at = int(time.time()) - 1
        db.commit()
    assert client.post("/api/v1/auth/refresh", headers=WEB).status_code == 401


def test_refresh_removes_expired_sessions_of_the_same_user(client):
    web_login(client)
    stale = client.post("/api/v1/auth/login", json=CREDENTIALS).json()["access_token"]
    with client.app.state.sessions() as db:
        db.get(AuthSession, digest_token(stale)).expires_at = int(time.time()) - 1
        db.commit()
    assert session_count(client) == 2
    assert client.post("/api/v1/auth/refresh", headers=WEB).status_code == 200
    assert session_count(client) == 2  # the stale one is gone, the refreshed one is new


def test_logout_ends_the_page_and_cookie_sessions(client):
    web_login(client)
    page = client.post("/api/v1/auth/refresh", headers=WEB).json()["access_token"]
    response = client.post("/api/v1/auth/logout", headers={**WEB, **auth(page)})
    assert response.status_code == 204
    cleared = response.headers["set-cookie"]
    assert cleared.startswith('solomeal_session="";') and "Max-Age=0" in cleared
    assert "Path=/api/v1/auth" in cleared
    assert session_count(client) == 0
    assert client.get("/api/v1/me", headers=auth(page)).status_code == 401


def test_logout_with_the_login_token_itself(client):
    token = web_login(client).json()["access_token"]
    assert client.post("/api/v1/auth/logout", headers=auth(token)).status_code == 204
    assert session_count(client) == 0


def test_logout_never_deletes_another_users_cookie_session(client):
    other = web_login(client, {"username": "other_user", "password": "a-strong-test-password"})
    other_cookie = other.json()["access_token"]
    client.cookies.clear()
    mine = client.post("/api/v1/auth/register", json=CREDENTIALS)
    assert mine.status_code == 201
    token = client.post("/api/v1/auth/login", json=CREDENTIALS).json()["access_token"]
    headers = {**auth(token), "Cookie": f"solomeal_session={other_cookie}"}
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/v1/me", headers=auth(other_cookie)).status_code == 200
