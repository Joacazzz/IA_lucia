import pytest


def test_secret_key_required_for_non_local_mongodb():
    from app.core.config import Settings

    with pytest.raises(ValueError, match="SECRET_KEY não definida"):
        Settings(
            _env_file=None,
            DATABASE_URL="",
            MONGODB_URI="mongodb+srv://example.mongodb.net/lucia",
            SECRET_KEY="",
        )


def test_admin_password_and_cors_are_secure_by_default(monkeypatch):
    from app.core.config import Settings

    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    settings = Settings(
        _env_file=None,
        DATABASE_URL="",
        MONGODB_URI="mongodb://localhost:27017",
        SECRET_KEY="test-secret",
    )

    assert settings.ADMIN_PASSWORD == ""
    assert settings.CORS_ORIGINS == ""
    assert settings.origins == []
