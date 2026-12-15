import datetime as dt

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from ...core.time import utcnow
from .base import Base


class LongTermMemory(Base):
    __tablename__ = "memorias_longo_prazo"
    __table_args__ = (
        Index("ix_memorias_tenant_scope", "tenant_key", "scope_type", "scope_id"),
        Index("ix_memorias_tenant_depto", "tenant_key", "departamento_chave"),
        Index("ix_memorias_tenant_owner", "tenant_key", "owner_user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_key: Mapped[str] = mapped_column(
        String(60), default="default", server_default="default", nullable=False, index=True
    )
    owner_user_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    departamento_chave: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    scope_type: Mapped[str] = mapped_column(String(30), index=True)
    scope_id: Mapped[str] = mapped_column(String(80), index=True)
    protocol_id: Mapped[int | None] = mapped_column(
        ForeignKey("protocolos.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    categoria: Mapped[str] = mapped_column(String(40), default="fato", index=True)
    titulo: Mapped[str] = mapped_column(String(200))
    conteudo: Mapped[str] = mapped_column(Text)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, default=dict)
    embedding: Mapped[list[float]] = mapped_column(JSON, default=list)
    aprovada: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", nullable=False, index=True
    )
    aprovada_por_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"),
        nullable=True,
    )
    aprovada_por_role: Mapped[str | None] = mapped_column(String(40), nullable=True)
    aprovada_em: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)
    atualizado_em: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class SessionSnapshot(Base):
    __tablename__ = "sessoes_snapshots"
    __table_args__ = (
        Index("ix_snapshots_tenant_scope", "tenant_key", "scope_type", "scope_id"),
        Index("ix_snapshots_tenant_criado", "tenant_key", "criado_em"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_key: Mapped[str] = mapped_column(
        String(60), default="default", server_default="default", nullable=False, index=True
    )
    owner_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    departamento_chave: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    scope_type: Mapped[str] = mapped_column(String(30), index=True)
    scope_id: Mapped[str] = mapped_column(String(80), index=True)
    protocol_id: Mapped[int | None] = mapped_column(
        ForeignKey("protocolos.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    protocolo_numero: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    gatilho: Mapped[str] = mapped_column(String(40), default="manual", index=True)
    estado_workflow: Mapped[str | None] = mapped_column(String(40), nullable=True)
    resumo: Mapped[str] = mapped_column(Text)
    decisoes: Mapped[list[str]] = mapped_column(JSON, default=list)
    pendencias: Mapped[list[str]] = mapped_column(JSON, default=list)
    proximos_passos: Mapped[list[str]] = mapped_column(JSON, default=list)
    total_eventos: Mapped[int] = mapped_column(Integer, default=0)
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)
