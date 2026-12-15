import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

KEY = Fernet.generate_key().decode()


@pytest.fixture(autouse=True)
def test_env(tmp_path, monkeypatch):
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False)
    monkeypatch.setenv("PHX_CREDSTORE", str(tmp_path / "credstore"))
    monkeypatch.setenv("PHX_CLIENT_ID", "cid")
    monkeypatch.setenv("PHX_CLIENT_SECRET", "csecret")
    monkeypatch.setenv("PHX_TOKEN_ENC_KEY", KEY)
    monkeypatch.setenv("X_REDIRECT_URI", "http://127.0.0.1:5176/x/api/auth/x/callback")
    monkeypatch.setenv("APP_URL", "http://127.0.0.1:5176/x/")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "app.sqlite"))
    import config

    config._sealed_cache = None
    yield
    config._sealed_cache = None


@pytest.fixture()
def client(test_env):
    from main import app

    with TestClient(app, follow_redirects=False) as test_client:
        yield test_client
