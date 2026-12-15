import os
import subprocess
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Sealed with `systemd-creds --user encrypt` into ~/.config/credstore.encrypted/<NAME>.cred.
# planethack-x.service passes them in via LoadCredentialEncrypted=, so a run under the
# unit reads $CREDENTIALS_DIRECTORY/<NAME>. A shell on the device decrypts the credstore
# file. Either one wins over backend/.env.local, which is the local-dev fallback.
# OAuth 1.0a consumer keys and the app-only bearer token are not in this list.
SEALED = (
    "PHX_CLIENT_ID",
    "PHX_CLIENT_SECRET",
    "PHX_TOKEN_ENC_KEY",
)

COOKIE_NAME = "phx_session"
COOKIE_PATH = "/x"
API_PREFIX = "/x/api"
SESSION_TTL_SECONDS = 30 * 24 * 60 * 60
OAUTH_STATE_TTL_SECONDS = 10 * 60

_sealed_cache: tuple[tuple[str, str], dict[str, str]] | None = None


def _credstore() -> Path:
    raw = os.environ.get("PHX_CREDSTORE", "~/.config/credstore.encrypted")
    return Path(raw).expanduser()


def read_sealed(name: str) -> str:
    """One sealed value, or "" when it is not there. Never logs the value."""
    run_dir = os.environ.get("CREDENTIALS_DIRECTORY")
    if run_dir:
        path = Path(run_dir) / name
        if path.is_file():
            return path.read_text().strip()
    cred = _credstore() / f"{name}.cred"
    if not cred.is_file():
        return ""
    try:
        out = subprocess.run(
            ["systemd-creds", "--user", "decrypt", f"--name={name}", str(cred), "-"],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def _sealed_values() -> dict[str, str]:
    global _sealed_cache
    key = (os.environ.get("CREDENTIALS_DIRECTORY", ""), os.environ.get("PHX_CREDSTORE", ""))
    if _sealed_cache and _sealed_cache[0] == key:
        return _sealed_cache[1]
    values = {name: read_sealed(name) for name in SEALED}
    _sealed_cache = (key, values)
    return values


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env.local", extra="ignore")

    PHX_CLIENT_ID: str = ""
    PHX_CLIENT_SECRET: str = ""
    PHX_TOKEN_ENC_KEY: str = ""

    X_REDIRECT_URI: str = "http://127.0.0.1:5176/x/api/auth/x/callback"
    APP_URL: str = "http://127.0.0.1:5176/x/"
    SQLITE_PATH: str = "./data/planethack-x.sqlite"
    COOKIE_SECURE: bool = False


def get_settings() -> Settings:
    settings = Settings()
    for name, value in _sealed_values().items():
        if value:
            setattr(settings, name, value)
    return settings
