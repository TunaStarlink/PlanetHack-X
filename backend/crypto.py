import hashlib

from cryptography.fernet import Fernet, InvalidToken

from config import get_settings


def require_key() -> None:
    key = get_settings().PHX_TOKEN_ENC_KEY
    if not key:
        raise RuntimeError(
            "PHX_TOKEN_ENC_KEY is not set. Generate one with: "
            'python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
        )
    try:
        Fernet(key.encode())
    except (ValueError, TypeError) as exc:
        raise RuntimeError("PHX_TOKEN_ENC_KEY is not a Fernet key") from exc


def _fernet() -> Fernet:
    require_key()
    return Fernet(get_settings().PHX_TOKEN_ENC_KEY.encode())


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken as exc:
        raise RuntimeError("stored token could not be decrypted") from exc


def session_id_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()
