import datetime as dt

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from ...core.time import utcnow
from .base import Base


class Protocol(Base):
    __tablename__ = "protocolos"
    __table_args__ = (
        Index("ix_protocolos_criado_id", "criado_em", "id"),
        Index("ix_protocolos_status_criado", "status", "criado_em"),
        Index("ix_protocolos_status_sla", "status", "sla_due_at"),
        Index("ix_protocolos_departamento_origem", "departamento_origem_chave"),
        Index("ix_protocolos_departamento_proximo", "departamento_proximo_chave"),
        Index("ix_protocolos_departamento_anterior", "departamento_anterior_chave"),
        Index(
            "ix_protocolos_descricao_trgm",
            "descricao",
            postgresql_using="gin",
            postgresql_ops={"descricao": "gin_trgm_ops"},
        ),
        Index(
            "ix_protocolos_numero_trgm",
            "numero",
            postgresql_using="gin",
            postgresql_ops={"numero": "gin_trgm_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    numero: Mapped[str | None] = mapped_column(String(40), unique=True, index=True, nullable=True)
    tenant_key: Mapped[str] = mapped_column(
        String(60), default="default", server_default="default", nullable=False, index=True
    )
    departamento_origem_chave: Mapped[str] = mapped_column(String(40), nullable=False)
    departamento_chave: Mapped[str] = mapped_column(String(40), index=True)
    departamento_proximo_chave: Mapped[str | None] = mapped_column(
        String(40), nullable=True
    )
    departamento_anterior_chave: Mapped[str | None] = mapped_column(
        String(40), nullable=True
    )
    criado_por_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    criado_por_nome: Mapped[str | None] = mapped_column(String(200), nullable=True)
    responsavel_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    responsavel_nome: Mapped[str | None] = mapped_column(String(200), nullable=True)
    legacy_nome_solicitante: Mapped[str | None] = mapped_column(
        "nome_solicitante", String(200), nullable=True
    )
    legacy_contato: Mapped[str | None] = mapped_column(
        "contato", String(200), nullable=True
    )
    descricao: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40), index=True)
    workflow_state: Mapped[str] = mapped_column(
        String(40), default="ABERTO", server_default="ABERTO", index=True
    )
    prioridade: Mapped[str] = mapped_column(
        String(20), default="normal", server_default="normal", nullable=False
    )
    critico: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", index=True
    )
    modelo_id: Mapped[int | None] = mapped_column(
        ForeignKey("protocolo_modelos.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    modelo_nome: Mapped[str | None] = mapped_column(String(160), nullable=True)
    dados_formulario: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    bloqueio_motivo: Mapped[str | None] = mapped_column(Text, nullable=True)
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    atualizado_em: Mapped[dt.datetime] = mapped_column(DateTime)
    legacy_assigned_atendente_id: Mapped[int | None] = mapped_column(
        "assigned_atendente_id", Integer, nullable=True
    )
    legacy_assigned_atendente_nome: Mapped[str | None] = mapped_column(
        "assigned_atendente_nome", String(200), nullable=True
    )
    sla_horas: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sla_due_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    sla_paused_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    sla_paused_seconds: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    sla_warning_sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    sla_breached_sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    escalonado_em: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    stalled_alert_sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    resolvido_em: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    cancelado_em: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    csat_nota: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    csat_comentario: Mapped[str | None] = mapped_column(Text, nullable=True)
    csat_avaliado_em: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    csat_avaliado_por_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"),
        nullable=True,
    )
    arquivado: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", index=True
    )
    arquivado_em: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class ProtocolHistory(Base):
    __tablename__ = "protocolo_historico"
    __table_args__ = (Index("ix_historico_protocolo_data", "protocol_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    protocol_id: Mapped[int] = mapped_column(Integer, index=True)
    numero: Mapped[str] = mapped_column(String(40))
    event: Mapped[str] = mapped_column(String(40))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    comentario: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor_id: Mapped[int] = mapped_column(Integer)
    actor_nome: Mapped[str] = mapped_column(String(200))
    actor_role: Mapped[str] = mapped_column(String(40))
    trigger_type: Mapped[str] = mapped_column(
        String(40), default="user", server_default="user", nullable=False
    )
    trigger_source: Mapped[str | None] = mapped_column(String(120), nullable=True)
    from_state: Mapped[str | None] = mapped_column(String(40), nullable=True)
    to_state: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)


@event.listens_for(ProtocolHistory, "before_update")
@event.listens_for(ProtocolHistory, "before_delete")
def _prevent_protocol_history_mutation(_mapper, _connection, _target) -> None:
    raise ValueError("O histórico de protocolos é imutável e não pode ser alterado ou excluído.")


class ProtocolAttachment(Base):
    __tablename__ = "protocolo_anexos"
    __table_args__ = (
        Index("ix_anexos_protocolo_historico", "protocol_id", "history_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    protocol_id: Mapped[int] = mapped_column(
        ForeignKey("protocolos.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    history_id: Mapped[int] = mapped_column(
        ForeignKey("protocolo_historico.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    nome_arquivo: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    tamanho_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    conteudo: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    criado_por_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"),
        nullable=True,
    )
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)


class ProtocolTemplate(Base):
    __tablename__ = "protocolo_modelos"
    __table_args__ = (
        UniqueConstraint("tenant_key", "departamento_chave", "nome", name="uq_modelo_tenant_depto_nome"),
        Index("ix_modelo_tenant_depto_ativo", "tenant_key", "departamento_chave", "ativo"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_key: Mapped[str] = mapped_column(
        String(60), default="default", server_default="default", nullable=False, index=True
    )
    departamento_chave: Mapped[str] = mapped_column(
        ForeignKey("departamentos.chave", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text, nullable=True)
    prioridade: Mapped[str] = mapped_column(
        String(20), default="normal", server_default="normal", nullable=False
    )
    sla_horas: Mapped[int | None] = mapped_column(Integer, nullable=True)
    campos: Mapped[list[dict]] = mapped_column(JSON, default=list)
    ativo: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False, index=True
    )
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    atualizado_em: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class ApprovalRequest(Base):
    __tablename__ = "aprovacoes"
    __table_args__ = (
        Index("ix_aprovacoes_status_criado", "status", "criado_em"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    acao: Mapped[str] = mapped_column(String(60), index=True)
    status: Mapped[str] = mapped_column(String(30), default="PENDENTE", index=True)
    protocol_id: Mapped[int | None] = mapped_column(
        ForeignKey("protocolos.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    protocolo_numero: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    departamento_chave: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    motivo: Mapped[str | None] = mapped_column(Text, nullable=True)
    solicitante_tipo: Mapped[str] = mapped_column(String(40), default="user", server_default="user")
    solicitante_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"),
        nullable=True,
    )
    solicitante_nome: Mapped[str] = mapped_column(String(200))
    aprovador_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"),
        nullable=True,
    )
    aprovador_nome: Mapped[str | None] = mapped_column(String(200), nullable=True)
    decisao_comentario: Mapped[str | None] = mapped_column(Text, nullable=True)
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)
    decidido_em: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    executado_em: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
