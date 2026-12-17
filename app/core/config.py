"""Configuração central. Tudo vem de variáveis de ambiente (ou .env em dev)."""
import logging
import secrets
from functools import lru_cache
from urllib.parse import quote, urlparse

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger("lucia")

_DEFAULT_LOCAL_DATABASE_URL = "postgresql+psycopg://lucia:lucia@localhost:5432/lucia"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str = ""
    POSTGRES_HOST: str = ""
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "lucia"
    POSTGRES_USER: str = "lucia"
    POSTGRES_PASSWORD: str = ""
    SECRET_KEY: str = ""
    CORS_ORIGINS: str = ""
    TOKEN_HORAS: int = 8
    TIMEZONE: str = "America/Sao_Paulo"

    # Usados apenas na primeira execução, quando ainda não existe nenhum usuário.
    ADMIN_EMAIL: str = "admin@lucia.com"
    ADMIN_PASSWORD: str = ""

    # Motor de SLA, escalonamento e aprovações humanas (Human-in-the-Loop).
    SLA_WORKER_ENABLED: bool = True
    SLA_CHECK_INTERVAL_SECONDS: int = 60
    SLA_WARNING_MINUTES: int = 60
    STALLED_PROTOCOL_HOURS: int = 24
    ALERT_WEBHOOK_URL: str = ""
    ALERT_WEBHOOK_SECRET: str = ""
    ALERT_WEBHOOK_TIMEOUT_SECONDS: int = 5
    ALERT_WEBHOOK_MAX_RETRIES: int = 3
    ALERT_WEBHOOK_RETRY_BACKOFF_SECONDS: float = 1.0
    REQUIRE_APPROVAL_FOR_CONFIG_CHANGES: bool = False

    # Integração máquina-a-máquina com o agente Hermes (rede interna Proxmox).
    HERMES_API_KEY: str = ""
    HERMES_ACTOR_NAME: str = "Agente Hermes"
    HERMES_TENANT_KEY: str = "default"
    HERMES_DEFAULT_ORIGIN_DEPARTMENT: str = "ti"
    HERMES_WEBHOOK_ECHO_SELF: bool = False

    # Memória contextual (curto prazo efêmero vs longo prazo persistente).
    MEMORY_SHORT_TERM_TTL_SECONDS: int = 3600
    MEMORY_SHORT_TERM_MAX_ITEMS: int = 40
    MEMORY_EMBEDDING_DIMS: int = 64

    # Segurança HTTP.
    ENABLE_API_DOCS: bool = True          # desative (false) em produção para ocultar /docs
    ENABLE_HSTS: bool = False             # ative quando a API for servida somente via HTTPS
    MAX_REQUEST_BODY_BYTES: int = 40 * 1024 * 1024  # 5 anexos de 5 MB em base64 + margem
    WS_MAX_MESSAGE_BYTES: int = 16_384
    WS_MAX_MESSAGES_PER_MINUTE: int = 120

    # E-mail transacional (SMTP) e recuperação de senha.
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = ""
    SMTP_FROM_NAME: str = "Sistema Lucía"
    SMTP_USE_TLS: bool = True
    SMTP_USE_SSL: bool = False
    SMTP_TIMEOUT_SECONDS: int = 10
    FRONTEND_URL: str = "http://localhost:5173"
    PASSWORD_RESET_TOKEN_MINUTES: int = 30

    @model_validator(mode="after")
    def _validar(self):
        if not self.DATABASE_URL.strip():
            if self.POSTGRES_HOST.strip():
                if self.POSTGRES_PORT < 1 or self.POSTGRES_PORT > 65535:
                    raise ValueError("POSTGRES_PORT deve estar entre 1 e 65535.")
                user = quote(self.POSTGRES_USER, safe="")
                password = quote(self.POSTGRES_PASSWORD, safe="")
                db_name = quote(self.POSTGRES_DB, safe="")
                auth = f"{user}:{password}" if self.POSTGRES_PASSWORD else user
                self.DATABASE_URL = (
                    f"postgresql+psycopg://{auth}@{self.POSTGRES_HOST.strip()}:{self.POSTGRES_PORT}/{db_name}"
                )
            else:
                self.DATABASE_URL = _DEFAULT_LOCAL_DATABASE_URL
        if self.DATABASE_URL.startswith("postgres://"):
            self.DATABASE_URL = "postgresql+psycopg://" + self.DATABASE_URL[len("postgres://"):]
        elif self.DATABASE_URL.startswith("postgresql://"):
            self.DATABASE_URL = "postgresql+psycopg://" + self.DATABASE_URL[len("postgresql://"):]
        if not self.DATABASE_URL.startswith(("postgresql+psycopg://", "sqlite://")):
            raise ValueError("DATABASE_URL deve apontar para PostgreSQL ou SQLite.")
        if not self.SECRET_KEY:
            if self.is_local_database:
                self.SECRET_KEY = secrets.token_urlsafe(48)
                log.warning("SECRET_KEY ausente: usando chave temporária (apenas desenvolvimento local).")
            else:
                raise ValueError(
                    "SECRET_KEY não definida. Gere uma com: "
                    "python -c \"import secrets; print(secrets.token_urlsafe(48))\""
                )
        if self.SMTP_USE_TLS and self.SMTP_USE_SSL:
            raise ValueError("SMTP_USE_TLS e SMTP_USE_SSL não podem ficar ativos simultaneamente.")
        if self.PASSWORD_RESET_TOKEN_MINUTES < 1:
            raise ValueError("PASSWORD_RESET_TOKEN_MINUTES deve ser maior ou igual a 1.")
        if self.SMTP_PORT < 1 or self.SMTP_PORT > 65535:
            raise ValueError("SMTP_PORT deve estar entre 1 e 65535.")
        if self.SMTP_TIMEOUT_SECONDS < 1:
            raise ValueError("SMTP_TIMEOUT_SECONDS deve ser maior ou igual a 1.")
        if self.ALERT_WEBHOOK_TIMEOUT_SECONDS < 1:
            raise ValueError("ALERT_WEBHOOK_TIMEOUT_SECONDS deve ser maior ou igual a 1.")
        if self.ALERT_WEBHOOK_MAX_RETRIES < 1:
            raise ValueError("ALERT_WEBHOOK_MAX_RETRIES deve ser maior ou igual a 1.")
        if self.ALERT_WEBHOOK_RETRY_BACKOFF_SECONDS < 0:
            raise ValueError("ALERT_WEBHOOK_RETRY_BACKOFF_SECONDS não pode ser negativo.")
        return self

    @property
    def is_local_database(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite://") or (
            urlparse(self.DATABASE_URL).hostname in {"localhost", "127.0.0.1"}
        )

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def smtp_from_address(self) -> str:
        return (self.SMTP_FROM_EMAIL or self.SMTP_USER).strip()

    @property
    def smtp_configured(self) -> bool:
        return bool(self.SMTP_HOST.strip() and self.smtp_from_address)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
