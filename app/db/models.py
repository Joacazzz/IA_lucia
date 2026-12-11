import datetime as dt

from sqlalchemy import (
    Boolean,
    Date,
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
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import JSON

from .documents import utcnow


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nome: Mapped[str] = mapped_column(String(200))
    sobrenome: Mapped[str | None] = mapped_column(String(120), nullable=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    telefone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    cpf: Mapped[str | None] = mapped_column(String(11), unique=True, index=True, nullable=True)
    foto_perfil: Mapped[str | None] = mapped_column(Text, nullable=True)
    status_presenca: Mapped[str] = mapped_column(
        String(40), default="disponivel", server_default="disponivel", nullable=False
    )
    senha_hash: Mapped[str] = mapped_column(String(255))
    papel: Mapped[str] = mapped_column(String(40), index=True)
    tenant_key: Mapped[str] = mapped_column(
        String(60), default="default", server_default="default", nullable=False, index=True
    )
    departamento_chave: Mapped[str | None] = mapped_column(String(40), nullable=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    pendente_aprovacao: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False, index=True
    )
    auth_version: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class Department(Base):
    __tablename__ = "departamentos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chave: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    nome: Mapped[str] = mapped_column(String(200))
    icone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    ramal: Mapped[str | None] = mapped_column(String(40), nullable=True)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    horario: Mapped[str | None] = mapped_column(String(200), nullable=True)
    descricao: Mapped[str | None] = mapped_column(Text, nullable=True)
    sla_horas: Mapped[int | None] = mapped_column(Integer, nullable=True)
    auto_atribuicao: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, index=True)


class Holiday(Base):
    __tablename__ = "feriados"
    __table_args__ = (
        UniqueConstraint("tenant_key", "data", "nome", name="uq_feriados_tenant_data_nome"),
        Index("ix_feriados_tenant_ativo_data", "tenant_key", "ativo", "data"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_key: Mapped[str] = mapped_column(
        String(60), default="default", server_default="default", nullable=False, index=True
    )
    data: Mapped[dt.date] = mapped_column(Date, nullable=False, index=True)
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    tipo: Mapped[str] = mapped_column(
        String(30), default="municipal", server_default="municipal", nullable=False
    )
    recorrente: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    ativo: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False, index=True
    )
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chave: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    nome: Mapped[str] = mapped_column(String(80))
    descricao: Mapped[str] = mapped_column(String(300), default="")
    permissoes: Mapped[list[str]] = mapped_column(JSON)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    sistema: Mapped[bool] = mapped_column(Boolean, default=False)
    criado_em: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class Attendant(Base):
    __tablename__ = "atendentes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nome: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    departamento_chave: Mapped[str] = mapped_column(String(40), index=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, index=True)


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


class LoginAttempt(Base):
    __tablename__ = "login_attempts"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)


class WSTicket(Base):
    __tablename__ = "ws_tickets"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), index=True)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    __table_args__ = (
        Index(
            "ix_password_reset_tokens_user_used_expires",
            "user_id",
            "used_at",
            "expires_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime, nullable=False, index=True)
    used_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class ChatConversation(Base):
    __tablename__ = "chat_conversations"
    __table_args__ = (
        Index("ix_chat_conv_tenant_last_msg", "tenant_key", "last_message_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_key: Mapped[str] = mapped_column(
        String(60), default="default", server_default="default", nullable=False, index=True
    )
    type: Mapped[str] = mapped_column(String(20), default="DIRECT", index=True)
    dm_key: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True, index=True)
    name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    last_message_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)


class ChatParticipant(Base):
    __tablename__ = "chat_participants"
    __table_args__ = (
        UniqueConstraint("conversation_id", "user_id", name="uq_chat_participant_conv_user"),
        Index("ix_chat_participants_user_conv", "user_id", "conversation_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("chat_conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    joined_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    last_read_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class DirectMessage(Base):
    __tablename__ = "direct_messages"
    __table_args__ = (
        Index("ix_direct_messages_conv_created_id", "conversation_id", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("chat_conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sender_user_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sender_nome: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    reply_to_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("direct_messages.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    edited_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    converted_protocol_numero: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)


class DirectMessageReaction(Base):
    __tablename__ = "direct_message_reactions"
    __table_args__ = (
        UniqueConstraint(
            "message_id",
            "user_id",
            "emoji",
            name="uq_dm_reaction_msg_user_emoji",
        ),
        Index("ix_dm_reactions_message_emoji", "message_id", "emoji"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int] = mapped_column(
        ForeignKey("direct_messages.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    emoji: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class DirectMessageAttachment(Base):
    __tablename__ = "direct_message_attachments"
    __table_args__ = (
        Index("ix_dm_anexos_conv_msg", "conversation_id", "message_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("chat_conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    message_id: Mapped[int] = mapped_column(
        ForeignKey("direct_messages.id", ondelete="CASCADE"),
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
