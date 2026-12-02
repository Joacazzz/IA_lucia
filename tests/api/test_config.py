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
