import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from config import get_settings


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = Path(get_settings().SQLITE_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                x_user_id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                display_name TEXT NOT NULL,
                avatar_url TEXT NOT NULL DEFAULT '',
                access_token TEXT NOT NULL,
                refresh_token TEXT NOT NULL,
                token_expires_at INTEGER NOT NULL,
                scopes TEXT NOT NULL DEFAULT '',
                reauth_required INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id_hash TEXT PRIMARY KEY,
                x_user_id TEXT NOT NULL REFERENCES users(x_user_id) ON DELETE CASCADE,
                expires_at INTEGER NOT NULL,
                created_at INTEGER NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS oauth_states (
                state TEXT PRIMARY KEY,
                verifier TEXT NOT NULL,
                expires_at INTEGER NOT NULL
            )
            """
        )


def save_state(state: str, verifier_enc: str, expires_at: int) -> None:
    now = int(time.time())
    with connect() as conn:
        conn.execute("DELETE FROM oauth_states WHERE expires_at < ?", (now,))
        conn.execute(
            "INSERT INTO oauth_states (state, verifier, expires_at) VALUES (?, ?, ?)",
            (state, verifier_enc, expires_at),
        )


def pop_state(state: str) -> str | None:
    now = int(time.time())
    with connect() as conn:
        row = conn.execute(
            "DELETE FROM oauth_states WHERE state = ? RETURNING verifier, expires_at",
            (state,),
        ).fetchone()
    if row is None or int(row["expires_at"]) < now:
        return None
    return str(row["verifier"])


def upsert_user(
    *,
    x_user_id: str,
    username: str,
    display_name: str,
    avatar_url: str,
    access_token: str,
    refresh_token: str,
    token_expires_at: int,
    scopes: str,
) -> None:
    now = int(time.time())
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO users (
                x_user_id, username, display_name, avatar_url,
                access_token, refresh_token, token_expires_at, scopes,
                reauth_required, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            ON CONFLICT(x_user_id) DO UPDATE SET
                username = excluded.username,
                display_name = excluded.display_name,
                avatar_url = excluded.avatar_url,
                access_token = excluded.access_token,
                refresh_token = excluded.refresh_token,
                token_expires_at = excluded.token_expires_at,
                scopes = excluded.scopes,
                reauth_required = 0,
                updated_at = excluded.updated_at
            """,
            (
                x_user_id,
                username,
                display_name,
                avatar_url,
                access_token,
                refresh_token,
                token_expires_at,
                scopes,
                now,
                now,
            ),
        )


def get_user(x_user_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE x_user_id = ?", (x_user_id,)).fetchone()
    return dict(row) if row else None


def update_tokens(
    x_user_id: str,
    *,
    access_token: str,
    refresh_token: str,
    token_expires_at: int,
    scopes: str,
) -> None:
    with connect() as conn:
        conn.execute(
            """
            UPDATE users
            SET access_token = ?, refresh_token = ?, token_expires_at = ?,
                scopes = ?, reauth_required = 0, updated_at = ?
            WHERE x_user_id = ?
            """,
            (access_token, refresh_token, token_expires_at, scopes, int(time.time()), x_user_id),
        )


def update_profile(
    x_user_id: str, *, username: str, display_name: str, avatar_url: str
) -> None:
    with connect() as conn:
        conn.execute(
            """
            UPDATE users
            SET username = ?, display_name = ?, avatar_url = ?, updated_at = ?
            WHERE x_user_id = ?
            """,
            (username, display_name, avatar_url, int(time.time()), x_user_id),
        )


def mark_reauth(x_user_id: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE users SET reauth_required = 1, updated_at = ? WHERE x_user_id = ?",
            (int(time.time()), x_user_id),
        )


def delete_user(x_user_id: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM users WHERE x_user_id = ?", (x_user_id,))


def create_session(id_hash: str, x_user_id: str, expires_at: int) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO sessions (id_hash, x_user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (id_hash, x_user_id, expires_at, int(time.time())),
        )


def get_session(id_hash: str) -> dict | None:
    now = int(time.time())
    with connect() as conn:
        row = conn.execute(
            "SELECT id_hash, x_user_id, expires_at FROM sessions WHERE id_hash = ?",
            (id_hash,),
        ).fetchone()
        if row is None:
            return None
        if int(row["expires_at"]) <= now:
            conn.execute("DELETE FROM sessions WHERE id_hash = ?", (id_hash,))
            return None
        return dict(row)


def delete_session(id_hash: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM sessions WHERE id_hash = ?", (id_hash,))
