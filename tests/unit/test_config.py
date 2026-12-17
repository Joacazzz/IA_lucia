import pytest


def test_secret_key_required_for_non_local_postgresql():
    from app.core.config import Settings

    with pytest.raises(ValueError, match="SECRET_KEY não definida"):
        Settings(
            _env_file=None,
            DATABASE_URL="postgresql+psycopg://user:password@example.com/lucia",
            SECRET_KEY="",
        )


def test_admin_password_and_cors_are_secure_by_default(monkeypatch):
    from app.core.config import Settings

    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    settings = Settings(
        _env_file=None,
        DATABASE_URL="sqlite://",
        SECRET_KEY="test-secret",
    )

    assert settings.ADMIN_PASSWORD == ""
    assert settings.CORS_ORIGINS == ""
    assert settings.origins == []


def test_mongodb_connection_settings_are_rejected():
    from app.core.config import Settings

    with pytest.raises(ValueError, match="DATABASE_URL deve apontar"):
        Settings(
            _env_file=None,
            DATABASE_URL="mongodb://localhost:27017",
            SECRET_KEY="test-secret",
        )


def test_common_postgres_url_is_normalized_for_psycopg():
    from app.core.config import Settings

    settings = Settings(
        _env_file=None,
        DATABASE_URL="postgres://u:p@localhost/db",
        SECRET_KEY="test-secret",
    )
    assert settings.DATABASE_URL == "postgresql+psycopg://u:p@localhost/db"


def test_smtp_settings_validation_and_configured_flag(monkeypatch):
    from app.core.config import Settings

    for key in (
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_USER",
        "SMTP_PASSWORD",
        "SMTP_FROM_EMAIL",
        "SMTP_USE_TLS",
        "SMTP_USE_SSL",
        "PASSWORD_RESET_TOKEN_MINUTES",
    ):
        monkeypatch.delenv(key, raising=False)

    default_settings = Settings(
        _env_file=None,
        DATABASE_URL="sqlite://",
        SECRET_KEY="test-secret",
    )
    assert default_settings.smtp_configured is False
    assert default_settings.PASSWORD_RESET_TOKEN_MINUTES == 30

    configured = Settings(
        _env_file=None,
        DATABASE_URL="sqlite://",
        SECRET_KEY="test-secret",
        SMTP_HOST="smtp.example.com",
        SMTP_USER="no-reply@example.com",
    )
    assert configured.smtp_configured is True
    assert configured.smtp_from_address == "no-reply@example.com"

    with pytest.raises(ValueError, match="SMTP_USE_TLS e SMTP_USE_SSL"):
        Settings(
            _env_file=None,
            DATABASE_URL="sqlite://",
            SECRET_KEY="test-secret",
            SMTP_USE_TLS=True,
            SMTP_USE_SSL=True,
        )

    with pytest.raises(ValueError, match="PASSWORD_RESET_TOKEN_MINUTES"):
        Settings(
            _env_file=None,
            DATABASE_URL="sqlite://",
            SECRET_KEY="test-secret",
            PASSWORD_RESET_TOKEN_MINUTES=0,
        )


def test_postgres_host_builds_url_encoded_database_url_and_requires_secret(monkeypatch):
    from app.core.config import Settings

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("SECRET_KEY", raising=False)

    with pytest.raises(ValueError, match="SECRET_KEY não definida"):
        Settings(
            _env_file=None,
            DATABASE_URL="",
            POSTGRES_HOST="postgres",
            POSTGRES_USER="lucia",
            POSTGRES_PASSWORD="s/en+ha=com@chars#especiais%",
            POSTGRES_DB="lucia",
            SECRET_KEY="",
        )

    cfg = Settings(
        _env_file=None,
        DATABASE_URL="",
        POSTGRES_HOST="postgres",
        POSTGRES_PORT=5432,
        POSTGRES_USER="lucia",
        POSTGRES_PASSWORD="s/en+ha=com@chars#especiais%",
        POSTGRES_DB="lucia",
        SECRET_KEY="test-secret-key-proxmox",
    )
    assert cfg.DATABASE_URL == (
        "postgresql+psycopg://lucia:s%2Fen%2Bha%3Dcom%40chars%23especiais%25@postgres:5432/lucia"
    )
    assert cfg.is_local_database is False
