import logging
import secrets
import time
from html import escape

import httpx
from fastapi import APIRouter, Cookie, Depends, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from config import (
    COOKIE_NAME,
    COOKIE_PATH,
    OAUTH_STATE_TTL_SECONDS,
    SESSION_TTL_SECONDS,
    get_settings,
)
from crypto import decrypt, encrypt, require_key, session_id_hash
import db
from services import x_oauth
from services.x_oauth import XOAuthError

router = APIRouter()
log = logging.getLogger("planethack_x")


def _app_url(query: str = "") -> str:
    base = get_settings().APP_URL
    if not base.endswith("/"):
        base += "/"
    if query:
        return f"{base}?{query}"
    return base


def _page(status: int, message: str) -> HTMLResponse:
    body = (
        "<!doctype html><html lang=en><meta charset=utf-8>"
        f"<title>PlanetHack-X</title><p>{escape(message)}</p></html>"
    )
    return HTMLResponse(body, status_code=status, headers={"Cache-Control": "no-store"})


def _config_error() -> str | None:
    settings = get_settings()
    if not settings.PHX_CLIENT_ID or not settings.PHX_CLIENT_SECRET:
        return "PHX_CLIENT_ID and PHX_CLIENT_SECRET are not set."
    try:
        require_key()
    except RuntimeError:
        return "PHX_TOKEN_ENC_KEY is not set."
    return None


def _set_session_cookie(response: Response, raw_id: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        raw_id,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        secure=get_settings().COOKIE_SECURE,
        samesite="lax",
        path=COOKIE_PATH,
    )
    response.headers["Cache-Control"] = "no-store"


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        COOKIE_NAME,
        path=COOKIE_PATH,
        secure=get_settings().COOKIE_SECURE,
        httponly=True,
        samesite="lax",
    )


def current_user(phx_session: str | None = Cookie(default=None)) -> dict:
    if not phx_session:
        raise HTTPException(status_code=401, detail="Not signed in")
    session = db.get_session(session_id_hash(phx_session))
    if session is None:
        raise HTTPException(status_code=401, detail="Not signed in")
    user = db.get_user(session["x_user_id"])
    if user is None:
        raise HTTPException(status_code=401, detail="Not signed in")
    return user


@router.get("/auth/x/start")
def start():
    problem = _config_error()
    if problem:
        return _page(503, problem)
    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(48)
    db.save_state(
        state,
        encrypt(verifier),
        int(time.time()) + OAUTH_STATE_TTL_SECONDS,
    )
    return RedirectResponse(
        x_oauth.authorize_url(state, verifier),
        status_code=302,
        headers={"Cache-Control": "no-store"},
    )


@router.get("/auth/x/callback")
def callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    if not state:
        return _page(400, "Missing sign-in state.")
    verifier_enc = db.pop_state(state)
    if not verifier_enc:
        return _page(400, "Unknown or expired sign-in attempt.")
    if error or not code:
        query = "error=denied" if error == "access_denied" else "error=token"
        return RedirectResponse(_app_url(query), status_code=302, headers={"Cache-Control": "no-store"})
    try:
        verifier = decrypt(verifier_enc)
        payload = x_oauth.exchange_code(code, verifier)
        access = payload.get("access_token")
        refresh = payload.get("refresh_token")
        if not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh:
            return RedirectResponse(_app_url("error=token"), status_code=302)
        profile = x_oauth.profile_from_me(x_oauth.fetch_me(access))
    except (XOAuthError, httpx.HTTPError) as exc:
        if isinstance(exc, XOAuthError):
            log.warning("x oauth callback failed: status=%s error=%s", exc.status, exc.error)
        else:
            log.warning("x oauth callback failed: %s", type(exc).__name__)
        return RedirectResponse(
            _app_url("error=token"),
            status_code=302,
            headers={"Cache-Control": "no-store"},
        )
    expires = int(time.time()) + int(payload.get("expires_in") or 7200)
    db.upsert_user(
        x_user_id=profile["x_user_id"],
        username=profile["username"],
        display_name=profile["display_name"],
        avatar_url=profile["avatar_url"],
        access_token=encrypt(access),
        refresh_token=encrypt(refresh),
        token_expires_at=expires,
        scopes=x_oauth._scope_text(payload),
    )
    raw_id = secrets.token_urlsafe(32)
    db.create_session(
        session_id_hash(raw_id),
        profile["x_user_id"],
        int(time.time()) + SESSION_TTL_SECONDS,
    )
    response = RedirectResponse(_app_url(), status_code=302, headers={"Cache-Control": "no-store"})
    _set_session_cookie(response, raw_id)
    return response


@router.get("/me")
def me(user: dict = Depends(current_user)):
    refreshed = False
    try:
        user, refreshed = x_oauth.ensure_fresh(user)
    except (XOAuthError, httpx.HTTPError) as exc:
        if isinstance(exc, XOAuthError):
            log.warning("x refresh failed: status=%s error=%s", exc.status, exc.error)
        else:
            log.warning("x refresh failed: %s", type(exc).__name__)
    if refreshed and not user["reauth_required"]:
        try:
            profile = x_oauth.profile_from_me(x_oauth.fetch_me(decrypt(user["access_token"])))
            db.update_profile(
                user["x_user_id"],
                username=profile["username"],
                display_name=profile["display_name"],
                avatar_url=profile["avatar_url"],
            )
            user = db.get_user(user["x_user_id"]) or user
        except (XOAuthError, httpx.HTTPError, RuntimeError) as exc:
            if isinstance(exc, XOAuthError):
                log.warning("x profile refresh failed: status=%s error=%s", exc.status, exc.error)
    return JSONResponse(
        {
            "signed_in": True,
            "x_user_id": user["x_user_id"],
            "username": user["username"],
            "display_name": user["display_name"],
            "avatar_url": user["avatar_url"],
            "reauth_required": bool(user["reauth_required"]),
        },
        headers={"Cache-Control": "no-store"},
    )


@router.post("/auth/logout")
def logout(phx_session: str | None = Cookie(default=None)):
    if phx_session:
        db.delete_session(session_id_hash(phx_session))
    response = Response(status_code=204)
    _clear_session_cookie(response)
    return response


@router.post("/auth/disconnect")
def disconnect(user: dict = Depends(current_user)):
    try:
        refresh = decrypt(user["refresh_token"]) if user["refresh_token"] else ""
    except RuntimeError:
        raise HTTPException(status_code=500, detail="Stored X token could not be read.")
    if refresh:
        try:
            status = x_oauth.revoke(refresh)
        except httpx.HTTPError:
            raise HTTPException(status_code=502, detail="Could not reach X to revoke access.")
        if status not in (200, 204, 400, 404):
            raise HTTPException(
                status_code=502,
                detail="X did not revoke access. Nothing was deleted.",
            )
    db.delete_user(user["x_user_id"])
    response = Response(status_code=204)
    _clear_session_cookie(response)
    return response
