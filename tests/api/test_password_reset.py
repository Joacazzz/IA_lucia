import datetime as dt
import smtplib
import uuid

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, delete, inspect, select

from app.api.routers import auth as auth_router
from app.core.config import Settings
from app.core.security import password_reset_digest
from app.db import database
from app.db.documents import utcnow
from app.db.models import LoginAttempt, PasswordResetToken, User
from app.services import email_service


@pytest.fixture(autouse=True)
def _clear_rate_limits():
    with database.SessionLocal() as db:
        db.execute(delete(LoginAttempt))
        db.commit()
    yield
    with database.SessionLocal() as db:
        db.execute(delete(LoginAttempt))
        db.commit()


def _create_user(client, auth, *, senha="senha-inicial-123", papel="user"):
    email = f"reset.{uuid.uuid4().hex[:8]}@lucia.com"
    res = client.post(
        "/usuarios",
        json={
            "nome": "Usuário Reset",
            "email": email,
            "senha": senha,
            "papel": papel,
            "departamento_chave": "ti",
        },
        headers=auth,
    )
    assert res.status_code == 201, res.text
    return res.json(), senha


def test_forgot_and_reset_password_full_flow(client, auth, monkeypatch):
    user, old_password = _create_user(client, auth)
    login_before = client.post(
        "/auth/login",
        json={"email": user["email"], "password": old_password},
    )
    assert login_before.status_code == 200
    old_jwt = login_before.json()["access_token"]

    sent_emails = []

    def fake_send(**kwargs):
        sent_emails.append(kwargs)
        return True

    monkeypatch.setattr(auth_router, "send_password_reset_email", fake_send)

    res_forgot = client.post("/auth/forgot-password", json={"email": user["email"].upper()})
    assert res_forgot.status_code == 200, res_forgot.text
    assert res_forgot.json()["mensagem"] == auth_router.FORGOT_PASSWORD_GENERIC_MESSAGE
    assert len(sent_emails) == 1

    raw_token = sent_emails[0]["token"]
    assert sent_emails[0]["to_email"] == user["email"]
    assert sent_emails[0]["expires_minutes"] >= 1

    # O token em claro nunca deve estar gravado no banco (somente o hash SHA-256).
    with database.SessionLocal() as db:
        record = db.scalar(
            select(PasswordResetToken).where(PasswordResetToken.user_id == user["id"])
        )
        assert record is not None
        assert record.token_hash != raw_token
        assert record.token_hash == password_reset_digest(raw_token)
        assert record.used_at is None
        assert record.expires_at > utcnow()

    new_password = "nova-senha-super-segura-456"
    res_reset = client.post(
        "/auth/reset-password",
        json={"token": raw_token, "senha_nova": new_password},
    )
    assert res_reset.status_code == 200, res_reset.text

    # Token deve ficar marcado como usado.
    with database.SessionLocal() as db:
        record = db.scalar(
            select(PasswordResetToken).where(
                PasswordResetToken.token_hash == password_reset_digest(raw_token)
            )
        )
        assert record is not None
        assert record.used_at is not None

    # JWT emitido antes do reset foi revogado (auth_version incrementado).
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {old_jwt}"}).status_code == 401

    # Senha antiga falha, nova senha funciona.
    assert client.post(
        "/auth/login",
        json={"email": user["email"], "password": old_password},
    ).status_code == 401
    login_after = client.post(
        "/auth/login",
        json={"email": user["email"], "password": new_password},
    )
    assert login_after.status_code == 200, login_after.text

    # Reutilização do mesmo token deve falhar.
    res_reuse = client.post(
        "/auth/reset-password",
        json={"token": raw_token, "senha_nova": "outra-senha-789"},
    )
    assert res_reuse.status_code == 400


def test_forgot_password_anti_enumeration_for_unknown_inactive_and_pending(client, auth, monkeypatch):
    sent_emails = []
    monkeypatch.setattr(
        auth_router,
        "send_password_reset_email",
        lambda **kwargs: sent_emails.append(kwargs) or True,
    )

    # 1. E-mail inexistente
    r_unknown = client.post("/auth/forgot-password", json={"email": "nao-existe@lucia.com"})
    assert r_unknown.status_code == 200
    assert r_unknown.json()["mensagem"] == auth_router.FORGOT_PASSWORD_GENERIC_MESSAGE

    # 2. Usuário inativo
    inactive_user, _ = _create_user(client, auth)
    assert client.patch(
        f"/usuarios/{inactive_user['id']}",
        json={"ativo": False},
        headers=auth,
    ).status_code == 200
    r_inactive = client.post("/auth/forgot-password", json={"email": inactive_user["email"]})
    assert r_inactive.status_code == 200
    assert r_inactive.json()["mensagem"] == auth_router.FORGOT_PASSWORD_GENERIC_MESSAGE

    # 3. Usuário pendente de aprovação
    pending_email = f"pendente.{uuid.uuid4().hex[:8]}@lucia.com"
    with database.SessionLocal() as db:
        db.add(
            User(
                nome="Pendente Reset",
                email=pending_email,
                senha_hash="hash-inutilizado",
                papel="user",
                ativo=False,
                pendente_aprovacao=True,
                criado_em=utcnow(),
            )
        )
        db.commit()
    r_pending = client.post("/auth/forgot-password", json={"email": pending_email})
    assert r_pending.status_code == 200
    assert r_pending.json()["mensagem"] == auth_router.FORGOT_PASSWORD_GENERIC_MESSAGE

    assert sent_emails == []


def test_reset_password_rejects_expired_and_invalid_tokens(client, auth, monkeypatch):
    user, _ = _create_user(client, auth)
    sent_emails = []
    monkeypatch.setattr(
        auth_router,
        "send_password_reset_email",
        lambda **kwargs: sent_emails.append(kwargs) or True,
    )

    assert client.post("/auth/forgot-password", json={"email": user["email"]}).status_code == 200
    raw_token = sent_emails[0]["token"]

    # Expira o token manualmente no banco.
    with database.SessionLocal() as db:
        record = db.scalar(
            select(PasswordResetToken).where(
                PasswordResetToken.token_hash == password_reset_digest(raw_token)
            )
        )
        record.expires_at = utcnow() - dt.timedelta(minutes=1)
        db.commit()

    res_expired = client.post(
        "/auth/reset-password",
        json={"token": raw_token, "senha_nova": "nova-senha-valida-1"},
    )
    assert res_expired.status_code == 400

    # Token aleatório inexistente.
    res_invalid = client.post(
        "/auth/reset-password",
        json={"token": "x" * 32, "senha_nova": "nova-senha-valida-1"},
    )
    assert res_invalid.status_code == 400

    # Validação de schema (senha curta / token curto).
    assert client.post(
        "/auth/reset-password",
        json={"token": "curto", "senha_nova": "1234567"},
    ).status_code == 422


def test_new_forgot_password_invalidates_previous_token(client, auth, monkeypatch):
    user, _ = _create_user(client, auth)
    sent_emails = []
    monkeypatch.setattr(
        auth_router,
        "send_password_reset_email",
        lambda **kwargs: sent_emails.append(kwargs) or True,
    )

    assert client.post("/auth/forgot-password", json={"email": user["email"]}).status_code == 200
    assert client.post("/auth/forgot-password", json={"email": user["email"]}).status_code == 200
    assert len(sent_emails) == 2

    first_token = sent_emails[0]["token"]
    second_token = sent_emails[1]["token"]
    assert first_token != second_token

    # Primeiro token foi invalidado ao solicitar o segundo.
    assert client.post(
        "/auth/reset-password",
        json={"token": first_token, "senha_nova": "tentativa-com-antigo-1"},
    ).status_code == 400

    # Segundo token funciona normalmente.
    assert client.post(
        "/auth/reset-password",
        json={"token": second_token, "senha_nova": "senha-com-segundo-2"},
    ).status_code == 200


def test_reset_password_rejects_user_deactivated_after_token_issue(client, auth, monkeypatch):
    user, _ = _create_user(client, auth)
    sent_emails = []
    monkeypatch.setattr(
        auth_router,
        "send_password_reset_email",
        lambda **kwargs: sent_emails.append(kwargs) or True,
    )

    assert client.post("/auth/forgot-password", json={"email": user["email"]}).status_code == 200
    raw_token = sent_emails[0]["token"]

    assert client.patch(
        f"/usuarios/{user['id']}",
        json={"ativo": False},
        headers=auth,
    ).status_code == 200

    res = client.post(
        "/auth/reset-password",
        json={"token": raw_token, "senha_nova": "nova-senha-1234"},
    )
    assert res.status_code == 400


def test_forgot_and_reset_password_rate_limits(client, monkeypatch):
    monkeypatch.setattr(auth_router, "send_password_reset_email", lambda **kwargs: True)
    email = f"rl.{uuid.uuid4().hex[:8]}@lucia.com"

    for _ in range(auth_router.FORGOT_PASSWORD_MAX_ATTEMPTS_PER_EMAIL):
        assert client.post("/auth/forgot-password", json={"email": email}).status_code == 200
    blocked_forgot = client.post("/auth/forgot-password", json={"email": email})
    assert blocked_forgot.status_code == 429
    assert int(blocked_forgot.headers["Retry-After"]) >= 1

    for _ in range(auth_router.RESET_PASSWORD_MAX_ATTEMPTS_PER_IP):
        assert client.post(
            "/auth/reset-password",
            json={"token": "a" * 32, "senha_nova": "nova-senha-1234"},
        ).status_code == 400
    blocked_reset = client.post(
        "/auth/reset-password",
        json={"token": "a" * 32, "senha_nova": "nova-senha-1234"},
    )
    assert blocked_reset.status_code == 429
    assert int(blocked_reset.headers["Retry-After"]) >= 1


def test_email_service_not_configured_returns_false():
    cfg = Settings(_env_file=None, DATABASE_URL="sqlite://", SECRET_KEY="test-secret", SMTP_HOST="")
    ok = email_service.send_password_reset_email(
        to_email="dest@lucia.com",
        nome="Ana",
        token="tok-1234567890abcdef",
        expires_minutes=30,
        smtp_settings=cfg,
    )
    assert ok is False


def test_email_service_starttls_sends_formatted_message(monkeypatch):
    calls = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            calls["init"] = (host, port, timeout)

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def ehlo(self):
            calls["ehlo"] = calls.get("ehlo", 0) + 1

        def starttls(self, context=None):
            calls["starttls"] = context is not None

        def login(self, user, password):
            calls["login"] = (user, password)

        def send_message(self, msg):
            calls["message"] = msg

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    cfg = Settings(
        _env_file=None,
        DATABASE_URL="sqlite://",
        SECRET_KEY="test-secret",
        SMTP_HOST="smtp.lucia.local",
        SMTP_PORT=587,
        SMTP_USER="mailer@lucia.local",
        SMTP_PASSWORD="secret",
        SMTP_FROM_EMAIL="no-reply@lucia.local",
        SMTP_FROM_NAME="Lucía",
        SMTP_USE_TLS=True,
        SMTP_USE_SSL=False,
        FRONTEND_URL="https://app.lucia.local/",
    )

    ok = email_service.send_password_reset_email(
        to_email="dest@lucia.com",
        nome="Ana <Admin>",
        token="token-teste-1234567890",
        expires_minutes=20,
        smtp_settings=cfg,
    )
    assert ok is True
    assert calls["init"] == ("smtp.lucia.local", 587, 10)
    assert calls["starttls"] is True
    assert calls["login"] == ("mailer@lucia.local", "secret")

    msg = calls["message"]
    assert msg["To"] == "dest@lucia.com"
    assert "no-reply@lucia.local" in msg["From"]
    plain_part = msg.get_body(preferencelist=("plain",)).get_content()
    html_part = msg.get_body(preferencelist=("html",)).get_content()
    assert "https://app.lucia.local/reset-password?token=token-teste-1234567890" in plain_part
    assert "20 minuto(s)" in plain_part
    assert "Ana &lt;Admin&gt;" in html_part


def test_email_service_ssl_and_error_handling(monkeypatch):
    ssl_calls = {}

    class FakeSMTPSSL:
        def __init__(self, host, port, timeout=None, context=None):
            ssl_calls["init"] = (host, port, timeout, context is not None)

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def login(self, user, password):
            ssl_calls["login"] = (user, password)

        def send_message(self, msg):
            ssl_calls["sent"] = msg["To"]

    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTPSSL)
    cfg = Settings(
        _env_file=None,
        DATABASE_URL="sqlite://",
        SECRET_KEY="test-secret",
        SMTP_HOST="smtp.ssl.local",
        SMTP_PORT=465,
        SMTP_USER="ssl@lucia.local",
        SMTP_PASSWORD="secret",
        SMTP_USE_TLS=False,
        SMTP_USE_SSL=True,
    )
    assert email_service.send_email(
        to_email="alvo@lucia.com",
        subject="Teste SSL",
        text_body="Corpo",
        smtp_settings=cfg,
    ) is True
    assert ssl_calls["init"] == ("smtp.ssl.local", 465, 10, True)
    assert ssl_calls["sent"] == "alvo@lucia.com"

    class FailingSMTPSSL(FakeSMTPSSL):
        def send_message(self, msg):
            raise smtplib.SMTPException("Falha simulada")

    monkeypatch.setattr(smtplib, "SMTP_SSL", FailingSMTPSSL)
    assert email_service.send_email(
        to_email="alvo@lucia.com",
        subject="Teste erro",
        text_body="Corpo",
        smtp_settings=cfg,
    ) is False


def test_alembic_migration_0017_upgrade_and_downgrade(tmp_path):
    db_file = tmp_path / "migration_test.db"
    engine = create_engine(f"sqlite:///{db_file}")

    cfg = Config("alembic.ini")
    with engine.begin() as connection:
        cfg.attributes["connection"] = connection
        command.upgrade(cfg, "0017_password_reset_tokens")
        assert "password_reset_tokens" in inspect(connection).get_table_names()

        command.downgrade(cfg, "0016_notifications_and_templates")
        assert "password_reset_tokens" not in inspect(connection).get_table_names()

        command.upgrade(cfg, "0017_password_reset_tokens")
        assert "password_reset_tokens" in inspect(connection).get_table_names()

    engine.dispose()
