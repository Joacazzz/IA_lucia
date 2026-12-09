"""Configuração central. Tudo vem de variáveis de ambiente (ou .env em dev)."""
import logging
import secrets
from functools import lru_cache
from urllib.parse import urlparse

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger("lucia")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str = "postgresql+psycopg://lucia:lucia@localhost:5432/lucia"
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
    REQUIRE_APPROVAL_FOR_CONFIG_CHANGES: bool = False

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

    @model_validator(mode="after")
    def _validar(self):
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
        return self

    @property
    def is_local_database(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite://") or (
            urlparse(self.DATABASE_URL).hostname in {"localhost", "127.0.0.1"}
        )

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
