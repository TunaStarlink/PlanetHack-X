import base64
import hashlib
import threading
import time
from urllib.parse import quote, urlencode

import httpx

from config import get_settings
from crypto import decrypt, encrypt
import db

AUTHORIZE_URL = "https://x.com/i/oauth2/authorize"
API_BASE = "https://api.x.com"

SCOPES = (
    "tweet.read",
    "tweet.write",
    "users.read",
    "offline.access",
    "media.write",
)

_refresh_lock = threading.Lock()


class XOAuthError(Exception):
    def __init__(self, status: int, error: str):
        self.status = status
        self.error = error
        super().__init__(error or f"x oauth failed ({status})")


def http_client() -> httpx.Client:
    return httpx.Client(timeout=20.0)


def code_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def basic_auth_header(client_id: str, client_secret: str) -> str:
    raw = f"{quote(client_id, safe='')}:{quote(client_secret, safe='')}".encode()
    return "Basic " + base64.b64encode(raw).decode("ascii")


def clean_avatar(url: str) -> str:
    if not url.startswith("https://"):
        return ""
    return url.replace("_normal.", "_200x200.")


def profile_from_me(data: dict) -> dict:
    user_id = data.get("id")
    username = data.get("username")
    if not user_id or not username:
        raise XOAuthError(502, "invalid_profile")
    return {
        "x_user_id": str(user_id),
        "username": str(username),
        "display_name": str(data.get("name") or username),
        "avatar_url": clean_avatar(str(data.get("profile_image_url") or "")),
    }


def authorize_url(state: str, verifier: str) -> str:
    settings = get_settings()
    query = urlencode(
        {
            "response_type": "code",
            "client_id": settings.PHX_CLIENT_ID,
            "redirect_uri": settings.X_REDIRECT_URI,
            "scope": " ".join(SCOPES),
            "state": state,
            "code_challenge": code_challenge(verifier),
            "code_challenge_method": "S256",
        },
        quote_via=quote,
    )
    return f"{AUTHORIZE_URL}?{query}"


def exchange_code(code: str, verifier: str) -> dict:
    settings = get_settings()
    return _token(
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": settings.X_REDIRECT_URI,
            "code_verifier": verifier,
            "client_id": settings.PHX_CLIENT_ID,
        }
    )


def refresh_grant(refresh_token: str) -> dict:
    settings = get_settings()
    return _token(
        {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": settings.PHX_CLIENT_ID,
        }
    )


def revoke(token: str) -> int:
    settings = get_settings()
    with http_client() as client:
        response = client.post(
            f"{API_BASE}/2/oauth2/revoke",
            data={
                "token": token,
                "token_type_hint": "refresh_token",
                "client_id": settings.PHX_CLIENT_ID,
            },
            headers=_auth_headers(),
        )
    return response.status_code


def fetch_me(access_token: str) -> dict:
    with http_client() as client:
        response = client.get(
            f"{API_BASE}/2/users/me",
            params={"user.fields": "profile_image_url"},
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if response.status_code >= 400:
            raise XOAuthError(response.status_code, _error_code(response))
        body = response.json()
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, dict):
        raise XOAuthError(response.status_code, "invalid_profile")
    return data


def ensure_fresh(user: dict) -> tuple[dict, bool]:
    """Return the user and whether a refresh just succeeded."""
    if user["reauth_required"]:
        return user, False
    if int(user["token_expires_at"]) > int(time.time()) + 60:
        return user, False
    with _refresh_lock:
        current = db.get_user(user["x_user_id"])
        if current is None:
            return user, False
        if current["reauth_required"] or int(current["token_expires_at"]) > int(time.time()) + 60:
            return current, False
        try:
            payload = refresh_grant(decrypt(current["refresh_token"]))
        except XOAuthError as exc:
            if exc.error == "invalid_grant":
                db.mark_reauth(current["x_user_id"])
                marked = db.get_user(current["x_user_id"])
                return marked or current, False
            raise
        access = payload.get("access_token")
        if not isinstance(access, str) or not access:
            raise XOAuthError(502, "invalid_token_response")
        rotated = payload.get("refresh_token")
        if not isinstance(rotated, str) or not rotated:
            rotated = decrypt(current["refresh_token"])
        expires = int(time.time()) + int(payload.get("expires_in") or 7200)
        db.update_tokens(
            current["x_user_id"],
            access_token=encrypt(access),
            refresh_token=encrypt(rotated),
            token_expires_at=expires,
            scopes=_scope_text(payload) or current["scopes"],
        )
        updated = db.get_user(current["x_user_id"])
        return updated or current, True


def _token(data: dict) -> dict:
    with http_client() as client:
        response = client.post(
            f"{API_BASE}/2/oauth2/token",
            data=data,
            headers=_auth_headers(),
        )
        if response.status_code >= 400:
            raise XOAuthError(response.status_code, _error_code(response))
        body = response.json()
    if not isinstance(body, dict):
        raise XOAuthError(response.status_code, "invalid_token_response")
    return body


def _auth_headers() -> dict[str, str]:
    settings = get_settings()
    return {
        "Authorization": basic_auth_header(settings.PHX_CLIENT_ID, settings.PHX_CLIENT_SECRET),
    }


def _error_code(response: httpx.Response) -> str:
    try:
        body = response.json()
    except Exception:
        return ""
    if isinstance(body, dict):
        return str(body.get("error") or "")
    return ""


def _scope_text(payload: dict) -> str:
    scope = payload.get("scope") or ""
    if isinstance(scope, list):
        return " ".join(str(part) for part in scope)
    return str(scope)
