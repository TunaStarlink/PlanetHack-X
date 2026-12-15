import base64
import sqlite3
from pathlib import Path
from urllib.parse import parse_qs, parse_qsl, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

import db
from config import get_settings
from crypto import decrypt
from services import x_oauth

AVATAR = "https://pbs.twimg.com/profile_images/abc_normal.jpg"
SCOPES = "tweet.read tweet.write users.read offline.access media.write"


class XApi:
    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.users = {
            "code-1": {
                "id": "42",
                "name": "Tuna Starlink",
                "username": "TunaStarlink",
                "profile_image_url": AVATAR,
            }
        }
        self.access = "access-1"
        self.refresh = "refresh-1"
        self.next_access = "access-2"
        self.next_refresh = "refresh-2"
        self.omit_refresh = False
        self.refresh_error = ""
        self.revoke_status = 200

    def install(self, monkeypatch):
        api = self

        def handler(request: httpx.Request) -> httpx.Response:
            api.calls.append(request)
            path = request.url.path
            if path.endswith("/oauth2/token"):
                form = dict(parse_qsl(request.content.decode()))
                if form.get("grant_type") == "refresh_token":
                    if api.refresh_error:
                        return httpx.Response(400, json={"error": api.refresh_error})
                    return _token(api.next_access, api.next_refresh)
                if form.get("code") not in api.users:
                    return httpx.Response(400, json={"error": "invalid_grant"})
                refresh = None if api.omit_refresh else api.refresh
                return _token(api.access, refresh)
            if path.endswith("/users/me"):
                code = _code_for(api, request)
                user = api.users.get(code) or api.users["code-1"]
                return httpx.Response(200, json={"data": user})
            if path.endswith("/oauth2/revoke"):
                return httpx.Response(api.revoke_status, json={})
            return httpx.Response(404, json={"error": "not_found"})

        def factory():
            return httpx.Client(transport=httpx.MockTransport(handler))

        monkeypatch.setattr(x_oauth, "http_client", factory)


def _token(access: str, refresh: str | None) -> httpx.Response:
    body = {
        "token_type": "bearer",
        "expires_in": 7200,
        "access_token": access,
        "scope": SCOPES,
    }
    if refresh is not None:
        body["refresh_token"] = refresh
    return httpx.Response(200, json=body)


def _code_for(api: XApi, request: httpx.Request) -> str:
    # The callback fetches /users/me with the access token just issued.
    # Map that back to the authorization code when a test has more than one user.
    for previous in reversed(api.calls):
        if previous.url.path.endswith("/oauth2/token"):
            form = dict(parse_qsl(previous.content.decode()))
            return form.get("code") or "code-1"
    return "code-1"


def _form(request: httpx.Request) -> dict[str, str]:
    return dict(parse_qsl(request.content.decode()))


def _basic(request: httpx.Request) -> str:
    header = request.headers["authorization"]
    encoded = header.split(" ", 1)[1]
    return base64.b64decode(encoded).decode()


@pytest.fixture()
def x(monkeypatch):
    api = XApi()
    api.install(monkeypatch)
    return api


def _db_path() -> Path:
    return Path(get_settings().SQLITE_PATH)


def _login(client, code="code-1"):
    start = client.get("/x/api/auth/x/start")
    assert start.status_code == 302
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    callback = client.get("/x/api/auth/x/callback", params={"code": code, "state": state})
    return start, callback


def test_start_is_pkce_s256_with_the_five_scopes(client, x):
    start = client.get("/x/api/auth/x/start")
    assert start.status_code == 302
    location = start.headers["location"]
    assert location.startswith("https://x.com/i/oauth2/authorize?")
    query = parse_qs(urlparse(location).query)
    assert query["response_type"] == ["code"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["scope"] == [SCOPES]
    assert query["client_id"] == ["cid"]
    assert query["redirect_uri"] == ["http://127.0.0.1:5176/x/api/auth/x/callback"]
    assert "csecret" not in location
    assert "PHX_CONSUMER" not in location
    state = query["state"][0]
    conn = sqlite3.connect(_db_path())
    stored = conn.execute("SELECT verifier FROM oauth_states WHERE state = ?", (state,)).fetchone()[0]
    conn.close()
    verifier = decrypt(stored)
    raw = _db_path().read_bytes()
    assert verifier.encode() not in raw
    assert x_oauth.code_challenge(verifier) == query["code_challenge"][0]
    callback = client.get("/x/api/auth/x/callback", params={"code": "code-1", "state": state})
    assert callback.status_code == 302
    token_call = next(call for call in x.calls if call.url.path.endswith("/oauth2/token"))
    form = _form(token_call)
    assert form["code_verifier"] == verifier
    assert form["grant_type"] == "authorization_code"
    assert form["client_id"] == "cid"
    assert _basic(token_call) == "cid:csecret"


def test_callback_stores_encrypted_tokens_and_sets_the_cookie(client, x):
    _, callback = _login(client)
    assert callback.status_code == 302
    assert callback.headers["location"] == "http://127.0.0.1:5176/x/"
    cookie = callback.headers["set-cookie"]
    lowered = cookie.lower()
    assert "httponly" in lowered
    assert "samesite=lax" in lowered
    assert "path=/x" in lowered
    assert "secure" not in lowered
    raw = _db_path().read_bytes()
    assert b"access-1" not in raw
    assert b"refresh-1" not in raw
    session = callback.cookies["phx_session"]
    assert session.encode() not in raw
    me = client.get("/x/api/me")
    assert me.status_code == 200
    body = me.json()
    assert body["username"] == "TunaStarlink"
    assert body["display_name"] == "Tuna Starlink"
    assert body["avatar_url"] == "https://pbs.twimg.com/profile_images/abc_200x200.jpg"
    assert body["x_user_id"] == "42"
    assert body["reauth_required"] is False
    user = db.get_user("42")
    assert decrypt(user["access_token"]) == "access-1"
    assert decrypt(user["refresh_token"]) == "refresh-1"


def test_me_requires_a_session(client):
    assert client.get("/x/api/me").status_code == 401


def test_state_is_single_use(client, x):
    start = client.get("/x/api/auth/x/start")
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    first = client.get("/x/api/auth/x/callback", params={"code": "code-1", "state": state})
    assert first.status_code == 302
    second = client.get("/x/api/auth/x/callback", params={"code": "code-1", "state": state})
    assert second.status_code == 400


def test_bad_state_does_not_call_x(client, x):
    res = client.get("/x/api/auth/x/callback", params={"code": "code-1", "state": "nope"})
    assert res.status_code == 400
    assert x.calls == []


def test_denied_sign_in_stores_nothing(client, x):
    start = client.get("/x/api/auth/x/start")
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    res = client.get(
        "/x/api/auth/x/callback",
        params={"error": "access_denied", "state": state},
    )
    assert res.status_code == 302
    assert res.headers["location"].endswith("?error=denied")
    assert db.get_user("42") is None
    assert x.calls == []


def test_missing_refresh_token_does_not_create_a_user(client, x):
    x.omit_refresh = True
    _, callback = _login(client)
    assert callback.headers["location"].endswith("?error=token")
    assert db.get_user("42") is None


def test_refresh_rotates_the_refresh_token(client, x):
    _login(client)
    conn = sqlite3.connect(_db_path())
    conn.execute("UPDATE users SET token_expires_at = 1")
    conn.commit()
    conn.close()
    me = client.get("/x/api/me")
    assert me.status_code == 200
    assert me.json()["reauth_required"] is False
    user = db.get_user("42")
    assert decrypt(user["refresh_token"]) == "refresh-2"
    assert decrypt(user["access_token"]) == "access-2"
    raw = _db_path().read_bytes()
    assert b"refresh-2" not in raw
    assert b"access-2" not in raw
    refresh_call = next(
        call
        for call in x.calls
        if call.url.path.endswith("/oauth2/token") and _form(call)["grant_type"] == "refresh_token"
    )
    assert _form(refresh_call)["refresh_token"] == "refresh-1"
    assert _basic(refresh_call) == "cid:csecret"
    me_calls = [call for call in x.calls if call.url.path.endswith("/users/me")]
    assert me_calls[-1].headers["authorization"] == "Bearer access-2"


def test_invalid_grant_asks_for_sign_in_again(client, x):
    _login(client)
    conn = sqlite3.connect(_db_path())
    conn.execute("UPDATE users SET token_expires_at = 1")
    conn.commit()
    conn.close()
    x.refresh_error = "invalid_grant"
    me = client.get("/x/api/me")
    assert me.status_code == 200
    assert me.json()["reauth_required"] is True
    assert db.get_user("42") is not None


def test_logout_keeps_the_user_and_does_not_revoke(client, x):
    _login(client)
    res = client.post("/x/api/auth/logout")
    assert res.status_code == 204
    assert client.get("/x/api/me").status_code == 401
    assert db.get_user("42") is not None
    assert not any(call.url.path.endswith("/oauth2/revoke") for call in x.calls)


def test_disconnect_revokes_the_current_refresh_token_and_deletes_the_user(client, x):
    _login(client)
    conn = sqlite3.connect(_db_path())
    conn.execute("UPDATE users SET token_expires_at = 1")
    conn.commit()
    conn.close()
    assert client.get("/x/api/me").status_code == 200
    res = client.post("/x/api/auth/disconnect")
    assert res.status_code == 204
    assert db.get_user("42") is None
    assert client.get("/x/api/me").status_code == 401
    revoke = next(call for call in x.calls if call.url.path.endswith("/oauth2/revoke"))
    assert _form(revoke)["token"] == "refresh-2"
    assert _form(revoke)["token_type_hint"] == "refresh_token"
    assert _basic(revoke) == "cid:csecret"


def test_disconnect_keeps_data_when_x_rejects_the_app(client, x):
    _login(client)
    x.revoke_status = 401
    res = client.post("/x/api/auth/disconnect")
    assert res.status_code == 502
    assert db.get_user("42") is not None


def test_two_users_are_isolated(x, test_env):
    from main import app

    x.users["code-2"] = {
        "id": "99",
        "name": "Other",
        "username": "other",
        "profile_image_url": "https://pbs.twimg.com/profile_images/zz_normal.png",
    }
    with TestClient(app, follow_redirects=False) as first, TestClient(app, follow_redirects=False) as second:
        x.access, x.refresh = "access-a", "refresh-a"
        _login(first, "code-1")
        x.access, x.refresh = "access-b", "refresh-b"
        _login(second, "code-2")
        assert first.get("/x/api/me").json()["username"] == "TunaStarlink"
        assert second.get("/x/api/me").json()["username"] == "other"


def test_basic_auth_quotes_the_client_secret(client, x, monkeypatch):
    monkeypatch.setenv("PHX_CLIENT_SECRET", "p@ss/word")
    _login(client)
    token_call = next(call for call in x.calls if call.url.path.endswith("/oauth2/token"))
    assert _basic(token_call) == "cid:p%40ss%2Fword"


def test_start_requires_a_client(client, monkeypatch):
    monkeypatch.setenv("PHX_CLIENT_ID", "")
    res = client.get("/x/api/auth/x/start")
    assert res.status_code == 503
    assert "PHX_CLIENT_ID" in res.text


def test_secure_cookie_when_configured(client, x, monkeypatch):
    monkeypatch.setenv("COOKIE_SECURE", "true")
    _, callback = _login(client)
    assert "secure" in callback.headers["set-cookie"].lower()


def test_no_post_route(client):
    assert client.post("/x/api/posts").status_code == 404
    assert client.post("/x/api/tweet").status_code == 404


def test_health(client):
    assert client.get("/x/api/health").json()["ok"] is True


def test_avatar_must_be_https():
    assert x_oauth.clean_avatar("javascript:alert(1)") == ""
    assert x_oauth.clean_avatar(AVATAR).endswith("_200x200.jpg")
