import datetime as dt

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...core.time import utcnow
from .base import Base


class MentionNotification(Base):
    __tablename__ = "notificacoes_mencoes"
    __table_args__ = (
        UniqueConstraint(
            "history_id",
            "recipient_user_id",
            name="uq_mencoes_historico_usuario",
        ),
        Index(
            "ix_mencoes_usuario_lida_criada",
            "recipient_user_id",
            "read_at",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recipient_user_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"),
        index=True,
    )
    history_id: Mapped[int] = mapped_column(
        ForeignKey("protocolo_historico.id", ondelete="CASCADE"),
    )
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    read_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class UserNotification(Base):
    __tablename__ = "notificacoes"
    __table_args__ = (
        Index("ix_notificacoes_user_read_created", "recipient_user_id", "read_at", "created_at"),
        Index("ix_notificacoes_tenant_user_tipo", "tenant_key", "recipient_user_id", "tipo"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_key: Mapped[str] = mapped_column(
        String(60), default="default", server_default="default", nullable=False, index=True
    )
    recipient_user_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tipo: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    severidade: Mapped[str] = mapped_column(
        String(20), default="info", server_default="info", nullable=False
    )
    titulo: Mapped[str] = mapped_column(String(160), nullable=False)
    mensagem: Mapped[str] = mapped_column(Text, nullable=False)
    protocolo_numero: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    departamento_chave: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)
    read_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True, index=True)
