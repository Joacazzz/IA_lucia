from typing import Optional

from pydantic import BaseModel, Field, field_validator

from .common import (
    ApprovalAction,
    ORM,
    ProtocolPriority,
    Status,
    TemplateFieldType,
    TriggerType,
    UtcDateTime,
    WorkflowState,
    _strip_optional,
)


class TemplateCampoIn(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{1,49}$")
    label: str = Field(min_length=2, max_length=120)
    type: TemplateFieldType = "text"
    required: bool = False
    placeholder: Optional[str] = Field(default=None, max_length=200)
    options: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("label", mode="before")
    @classmethod
    def strip_field_label(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("placeholder", mode="before")
    @classmethod
    def clean_field_placeholder(cls, value):
        return _strip_optional(value)


class ProtocoloModeloIn(BaseModel):
    departamento_chave: str = Field(min_length=2, max_length=40)
    nome: str = Field(min_length=2, max_length=160)
    descricao: Optional[str] = Field(default=None, max_length=600)
    prioridade: ProtocolPriority = "normal"
    sla_horas: Optional[int] = Field(default=None, ge=1, le=8760)
    campos: list[TemplateCampoIn] = Field(default_factory=list, max_length=25)

    @field_validator("nome", mode="before")
    @classmethod
    def strip_model_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("descricao", mode="before")
    @classmethod
    def clean_model_desc(cls, value):
        return _strip_optional(value)


class ProtocoloModeloUpdate(BaseModel):
    nome: Optional[str] = Field(default=None, min_length=2, max_length=160)
    descricao: Optional[str] = Field(default=None, max_length=600)
    prioridade: Optional[ProtocolPriority] = None
    sla_horas: Optional[int] = Field(default=None, ge=1, le=8760)
    campos: Optional[list[TemplateCampoIn]] = Field(default=None, max_length=25)
    ativo: Optional[bool] = None

    @field_validator("nome", mode="before")
    @classmethod
    def strip_model_update_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("descricao", mode="before")
    @classmethod
    def clean_model_update_desc(cls, value):
        return _strip_optional(value)


class ProtocoloModeloOut(ORM):
    id: int
    departamento_chave: str
    nome: str
    descricao: Optional[str] = None
    prioridade: ProtocolPriority = "normal"
    sla_horas: Optional[int] = None
    campos: list[dict] = Field(default_factory=list)
    ativo: bool = True
    criado_em: UtcDateTime
    atualizado_em: UtcDateTime


class ProtocoloAnexoIn(BaseModel):
    nome_arquivo: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=3, max_length=100)
    conteudo_base64: str = Field(min_length=4, max_length=7_500_000)


class ProtocoloAnexoOut(ORM):
    id: int
    nome_arquivo: str
    content_type: str
    tamanho_bytes: int
    criado_em: UtcDateTime


class ProtoCreate(BaseModel):
    departamento_origem_chave: Optional[str] = None
    departamento_chave: str
    departamento_proximo_chave: Optional[str] = None
    descricao: str = Field(default="", max_length=10_000)
    prioridade: Optional[ProtocolPriority] = None
    critico: bool = False
    modelo_id: Optional[int] = None
    dados_formulario: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
    anexos: list[ProtocoloAnexoIn] = Field(default_factory=list, max_length=5)


class ProtoUpdate(BaseModel):
    status: Optional[Status] = None
    workflow_state: Optional[WorkflowState] = None
    descricao: Optional[str] = Field(default=None, max_length=10_000)
    responsavel_user_id: Optional[int] = None
    prioridade: Optional[ProtocolPriority] = None
    critico: Optional[bool] = None
    arquivado: Optional[bool] = None
    motivo: Optional[str] = Field(default=None, max_length=500)


class ProtocoloOut(ORM):
    id: int
    numero: str
    departamento_origem_chave: str
    departamento_chave: str
    departamento_proximo_chave: Optional[str] = None
    departamento_anterior_chave: Optional[str] = None
    criado_por_user_id: Optional[int] = None
    criado_por_nome: Optional[str] = None
    descricao: Optional[str] = None
    responsavel_user_id: Optional[int] = None
    responsavel_nome: Optional[str] = None
    sla_horas: Optional[int] = None
    sla_due_at: Optional[UtcDateTime] = None
    sla_paused_at: Optional[UtcDateTime] = None
    sla_paused_seconds: int = 0
    sla_warning_sent_at: Optional[UtcDateTime] = None
    sla_breached_sent_at: Optional[UtcDateTime] = None
    escalonado_em: Optional[UtcDateTime] = None
    stalled_alert_sent_at: Optional[UtcDateTime] = None
    resolvido_em: Optional[UtcDateTime] = None
    cancelado_em: Optional[UtcDateTime] = None
    csat_nota: Optional[int] = None
    csat_comentario: Optional[str] = None
    csat_avaliado_em: Optional[UtcDateTime] = None
    arquivado: bool = False
    arquivado_em: Optional[UtcDateTime] = None
    status: str
    workflow_state: WorkflowState = "ABERTO"
    prioridade: ProtocolPriority = "normal"
    critico: bool = False
    modelo_id: Optional[int] = None
    modelo_nome: Optional[str] = None
    dados_formulario: Optional[dict[str, str | int | float | bool | None]] = None
    bloqueio_motivo: Optional[str] = None
    criado_em: UtcDateTime
    atualizado_em: UtcDateTime


class ProtocoloTransicaoIn(BaseModel):
    para_estado: WorkflowState
    motivo: Optional[str] = Field(default=None, max_length=500)
    trigger_type: TriggerType = "user"
    trigger_source: Optional[str] = Field(default=None, max_length=120)


class ProtocoloAvaliacaoIn(BaseModel):
    nota: int = Field(ge=1, le=5)
    comentario: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("comentario", mode="before")
    @classmethod
    def clean_csat_comment(cls, value):
        return _strip_optional(value)


class ProtocoloIntencaoIn(BaseModel):
    intencao: Optional[str] = Field(default=None, max_length=60)
    mensagem: Optional[str] = Field(default=None, max_length=2000)
    confianca: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    modelo: Optional[str] = Field(default=None, max_length=80)
    trigger_type: TriggerType = "ia"
    trigger_source: Optional[str] = Field(default=None, max_length=120)
    motivo: Optional[str] = Field(default=None, max_length=500)
    dados: dict[str, object] = Field(default_factory=dict)


class AprovacaoCreateIn(BaseModel):
    acao: ApprovalAction
    protocolo_numero: Optional[str] = Field(default=None, max_length=40)
    departamento_chave: Optional[str] = Field(default=None, max_length=40)
    payload: dict[str, object] = Field(default_factory=dict)
    motivo: Optional[str] = Field(default=None, max_length=500)
    solicitante_tipo: TriggerType = "user"
    trigger_source: Optional[str] = Field(default=None, max_length=120)


class AprovacaoDecisaoIn(BaseModel):
    comentario: Optional[str] = Field(default=None, max_length=500)


class AprovacaoOut(ORM):
    id: int
    acao: str
    status: str
    protocol_id: Optional[int] = None
    protocolo_numero: Optional[str] = None
    departamento_chave: Optional[str] = None
    payload: dict[str, object] = Field(default_factory=dict)
    motivo: Optional[str] = None
    solicitante_tipo: str
    solicitante_user_id: Optional[int] = None
    solicitante_nome: str
    aprovador_user_id: Optional[int] = None
    aprovador_nome: Optional[str] = None
    decisao_comentario: Optional[str] = None
    criado_em: UtcDateTime
    decidido_em: Optional[UtcDateTime] = None
    executado_em: Optional[UtcDateTime] = None


class WorkflowExecucaoOut(BaseModel):
    executado: bool
    mensagem: str
    intencao_detectada: Optional[str] = None
    confianca: Optional[float] = None
    protocolo: ProtocoloOut
    aprovacao_pendente: Optional[AprovacaoOut] = None


class SlaScanOut(BaseModel):
    verificados: int
    alertas_pre_sla: int
    escalonamentos_sla: int
    alertas_parados: int
    webhooks_enviados: int
    eventos: list[dict[str, object]] = Field(default_factory=list)


class ProtocoloComentarioIn(BaseModel):
    comentario: str = Field(default="", max_length=5000)
    mencoes_user_ids: list[int] = Field(default_factory=list, max_length=50)
    anexos: list[ProtocoloAnexoIn] = Field(default_factory=list, max_length=5)

    @field_validator("comentario")
    @classmethod
    def strip_comentario(cls, value):
        return value.strip()

    @field_validator("mencoes_user_ids")
    @classmethod
    def unique_mentions(cls, value):
        return list(dict.fromkeys(value))


class ProtocoloHistoricoOut(ORM):
    id: int
    event: str
    details: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
    comentario: Optional[str] = None
    actor_id: int
    actor_nome: str
    actor_role: str
    trigger_type: str = "user"
    trigger_source: Optional[str] = None
    from_state: Optional[str] = None
    to_state: Optional[str] = None
    created_at: UtcDateTime
    anexos: list[ProtocoloAnexoOut] = Field(default_factory=list)
