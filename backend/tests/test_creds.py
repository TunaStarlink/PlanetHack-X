import config
from config import SEALED, get_settings
from cryptography.fernet import Fernet


def test_sealed_names_are_the_oauth2_client_and_the_fernet_key():
    assert SEALED == ("PHX_CLIENT_ID", "PHX_CLIENT_SECRET", "PHX_TOKEN_ENC_KEY")


def test_consumer_key_and_bearer_token_are_not_settings(monkeypatch):
    monkeypatch.setenv("PHX_CONSUMER_KEY", "do-not-load")
    monkeypatch.setenv("PHX_CONSUMER_KEY_SECRET", "do-not-load")
    monkeypatch.setenv("PHX_BEARER_TOKEN", "do-not-load")
    monkeypatch.setenv("X_CLIENT_ID", "planethack-client")
    dumped = get_settings().model_dump()
    assert "PHX_CONSUMER_KEY" not in dumped
    assert "PHX_CONSUMER_KEY_SECRET" not in dumped
    assert "PHX_BEARER_TOKEN" not in dumped
    assert "X_CLIENT_ID" not in dumped
    assert dumped["PHX_CLIENT_ID"] == "cid"


def test_env_file_values_are_the_fallback(monkeypatch):
    monkeypatch.setenv("PHX_CLIENT_ID", "from-env")
    assert get_settings().PHX_CLIENT_ID == "from-env"


def test_credentials_directory_wins_over_env(monkeypatch, tmp_path):
    creds = tmp_path / "run"
    creds.mkdir()
    (creds / "PHX_CLIENT_ID").write_text("from-systemd\n")
    (creds / "PHX_TOKEN_ENC_KEY").write_text(Fernet.generate_key().decode() + "\n")
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(creds))
    monkeypatch.setenv("PHX_CLIENT_ID", "from-env")
    settings = get_settings()
    assert settings.PHX_CLIENT_ID == "from-systemd"
    assert settings.PHX_CLIENT_SECRET == "csecret"


def test_credstore_decrypt_wins_over_env(monkeypatch, tmp_path):
    store = tmp_path / "store"
    store.mkdir()
    (store / "PHX_CLIENT_SECRET.cred").write_text("blob")
    (store / "PHX_CONSUMER_KEY.cred").write_text("blob")
    (store / "PHX_BEARER_TOKEN.cred").write_text("blob")
    monkeypatch.setenv("PHX_CREDSTORE", str(store))
    monkeypatch.setenv("PHX_CLIENT_SECRET", "from-env")
    seen = []

    def fake_run(cmd, **_kwargs):
        seen.append(list(cmd))

        class Result:
            returncode = 0
            stdout = "from-credstore\n"

        return Result()

    monkeypatch.setattr(config.subprocess, "run", fake_run)
    assert get_settings().PHX_CLIENT_SECRET == "from-credstore"
    assert seen == [
        [
            "systemd-creds",
            "--user",
            "decrypt",
            "--name=PHX_CLIENT_SECRET",
            str(store / "PHX_CLIENT_SECRET.cred"),
            "-",
        ]
    ]


def test_missing_systemd_creds_falls_back_to_env(monkeypatch, tmp_path):
    store = tmp_path / "store"
    store.mkdir()
    (store / "PHX_CLIENT_ID.cred").write_text("blob")
    monkeypatch.setenv("PHX_CREDSTORE", str(store))
    monkeypatch.setenv("PHX_CLIENT_ID", "from-env")

    def missing(*_args, **_kwargs):
        raise FileNotFoundError("systemd-creds")

    monkeypatch.setattr(config.subprocess, "run", missing)
    assert get_settings().PHX_CLIENT_ID == "from-env"
