import datetime as dt
import re
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, PlainSerializer, field_validator

Status = Literal["Aberto", "Em andamento", "Resolvido", "Cancelado"]
WorkflowState = Literal[
    "ABERTO",
    "AGUARDANDO_DADO",
    "EM_EXECUCAO",
    "BLOQUEADO",
    "CONCLUIDO",
]
TriggerType = Literal["user", "ia", "worker", "approval", "webhook"]
ApprovalAction = Literal[
    "encerrar_protocolo_critico",
    "notificacao_externa",
    "alterar_configuracao",
]
ApprovalStatus = Literal["PENDENTE", "APROVADA", "REJEITADA"]
MemoryScopeType = Literal["usuario", "departamento", "protocolo", "global"]
MemoryCategory = Literal["fato", "decisao", "preferencia", "pendencia", "resumo"]
SnapshotTrigger = Literal["pausado", "encerrado", "manual"]
PresenceStatus = Literal[
    "disponivel",
    "ausente",
    "volto_ja",
    "horario_almoco",
    "em_reuniao",
    "home_office",
]
HolidayType = Literal["nacional", "estadual", "municipal", "ponto_facultativo"]
ProtocolPriority = Literal["baixa", "normal", "alta", "critica"]
TemplateFieldType = Literal["text", "textarea", "select", "number", "date"]
NotificationSeverity = Literal["info", "warning", "critical", "success"]

_SAFE_PHOTO_RE = re.compile(
    r"^(data:image/(png|jpeg|jpg|webp);base64,[A-Za-z0-9+/=]+|https://[^\s]+)$"
)


def _validate_foto_perfil(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Foto de perfil inválida.")
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > 500_000:
        raise ValueError("A foto de perfil excede o tamanho máximo permitido.")
    if not _SAFE_PHOTO_RE.match(cleaned):
        raise ValueError("Formato de imagem inválido. Utilize PNG, JPG, WebP ou URL HTTPS.")
    return cleaned


def _normalize_email(value):
    return value.strip().lower() if isinstance(value, str) else value


def _strip_optional(value):
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    return value


def _normalize_cpf(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("CPF inválido.")
    digits = re.sub(r"\D", "", value)
    if len(digits) != 11 or len(set(digits)) == 1:
        raise ValueError("CPF inválido.")
    for check_pos in (9, 10):
        total = sum(int(digits[i]) * (check_pos + 1 - i) for i in range(check_pos))
        expected = (total * 10) % 11
        if expected == 10:
            expected = 0
        if int(digits[check_pos]) != expected:
            raise ValueError("CPF inválido.")
    return digits


def _normalize_telefone(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Informe um telefone válido com DDD.")
    digits = re.sub(r"\D", "", value)
    if len(digits) not in (10, 11):
        raise ValueError("Informe um telefone válido com DDD (10 ou 11 dígitos).")
    return digits


def _utc_iso(v: Optional[dt.datetime]) -> Optional[str]:
    # O banco guarda UTC sem fuso. Sem o offset o navegador interpreta como horário
    # local e mostra a data com 3 h de diferença.
    if v is None:
        return None
    if v.tzinfo is None:
        v = v.replace(tzinfo=dt.timezone.utc)
    return v.isoformat()


UtcDateTime = Annotated[dt.datetime, PlainSerializer(_utc_iso, return_type=Optional[str])]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ── Auth ──
class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return _normalize_email(value)


class CadastroIn(BaseModel):
    nome: str = Field(min_length=1, max_length=80)
    sobrenome: str = Field(min_length=1, max_length=120)
    email: EmailStr
    telefone: str = Field(min_length=10, max_length=25)
    cpf: str = Field(min_length=11, max_length=20)
    senha: str = Field(min_length=8, max_length=72)

    @field_validator("nome", "sobrenome", mode="before")
    @classmethod
    def strip_name_parts(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return _normalize_email(value)

    @field_validator("telefone")
    @classmethod
    def validate_telefone(cls, value):
        return _normalize_telefone(value)

    @field_validator("cpf")
    @classmethod
    def validate_cpf(cls, value):
        return _normalize_cpf(value)


class WSTicketOut(BaseModel):
    ticket: str
    expires_in: int


class TrocarSenhaIn(BaseModel):
    senha_atual: str = Field(min_length=1, max_length=256)
    senha_nova: str = Field(min_length=8, max_length=72)


class ForgotPasswordIn(BaseModel):
    email: EmailStr

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return _normalize_email(value)


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    senha_nova: str = Field(min_length=8, max_length=72)

    @field_validator("token", mode="before")
    @classmethod
    def strip_token(cls, value):
        return value.strip() if isinstance(value, str) else value


class UsuarioOut(ORM):
    id: int
    nome: str
    sobrenome: Optional[str] = None
    email: str
    telefone: Optional[str] = None
    cpf: Optional[str] = None
    foto_perfil: Optional[str] = None
    status_presenca: PresenceStatus = "disponivel"
    papel: str
    papel_nome: str = ""
    tenant_key: str = "default"
    departamento_chave: Optional[str] = None
    departamento_nome: Optional[str] = None
    departamento_icone: Optional[str] = None
    ativo: bool
    pendente_aprovacao: bool = False
    permissoes: list[str] = Field(default_factory=list)


class CadastroOut(BaseModel):
    pendente_aprovacao: bool = True
    mensagem: str
    user: UsuarioOut


class UsuarioPublicoOut(ORM):
    """Projeção mínima de usuário para listas abertas (menções, responsáveis).

    Não expõe dados pessoais sensíveis (CPF, telefone) nem a matriz de permissões.
    """
    id: int
    nome: str
    email: str
    foto_perfil: Optional[str] = None
    status_presenca: PresenceStatus = "disponivel"
    papel: str
    departamento_chave: Optional[str] = None
    ativo: bool


class PerfilUpdateIn(BaseModel):
    nome: Optional[str] = Field(default=None, min_length=1, max_length=200)
    sobrenome: Optional[str] = Field(default=None, max_length=120)
    telefone: Optional[str] = None
    foto_perfil: Optional[str] = None
    status_presenca: Optional[PresenceStatus] = None

    @field_validator("sobrenome", "telefone", mode="before")
    @classmethod
    def clean_optional_fields(cls, value):
        return _strip_optional(value)

    @field_validator("telefone")
    @classmethod
    def validate_optional_telefone(cls, value):
        return _normalize_telefone(value) if value is not None else None

    @field_validator("foto_perfil")
    @classmethod
    def validate_foto(cls, value):
        return _validate_foto_perfil(value)


class UsuarioIn(BaseModel):
    nome: str
    sobrenome: Optional[str] = Field(default=None, max_length=120)
    email: EmailStr
    telefone: Optional[str] = None
    cpf: Optional[str] = None
    senha: str = Field(min_length=8, max_length=72)
    papel: str = Field(default="atendente", min_length=2, max_length=40)
    departamento_chave: Optional[str] = None

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return _normalize_email(value)

    @field_validator("sobrenome", "telefone", "cpf", mode="before")
    @classmethod
    def clean_optional_fields(cls, value):
        return _strip_optional(value)

    @field_validator("telefone")
    @classmethod
    def validate_optional_telefone(cls, value):
        return _normalize_telefone(value) if value is not None else None

    @field_validator("cpf")
    @classmethod
    def validate_optional_cpf(cls, value):
        return _normalize_cpf(value) if value is not None else None


class UsuarioUpdate(BaseModel):
    nome: Optional[str] = Field(default=None, min_length=1, max_length=200)
    sobrenome: Optional[str] = Field(default=None, max_length=120)
    email: Optional[EmailStr] = None
    telefone: Optional[str] = None
    cpf: Optional[str] = None
    foto_perfil: Optional[str] = None
    status_presenca: Optional[PresenceStatus] = None
    papel: Optional[str] = Field(default=None, min_length=2, max_length=40)
    departamento_chave: Optional[str] = None
    ativo: Optional[bool] = None

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return _normalize_email(value)

    @field_validator("sobrenome", "telefone", "cpf", mode="before")
    @classmethod
    def clean_optional_fields(cls, value):
        return _strip_optional(value)

    @field_validator("telefone")
    @classmethod
    def validate_optional_telefone(cls, value):
        return _normalize_telefone(value) if value is not None else None

    @field_validator("cpf")
    @classmethod
    def validate_optional_cpf(cls, value):
        return _normalize_cpf(value) if value is not None else None

    @field_validator("foto_perfil")
    @classmethod
    def validate_foto(cls, value):
        return _validate_foto_perfil(value)


class UsuarioResetSenhaIn(BaseModel):
    senha_nova: str = Field(min_length=8, max_length=72)


class UsuarioAprovarIn(BaseModel):
    departamento_chave: str = Field(min_length=1, max_length=40)
    papel: Optional[str] = Field(default=None, min_length=2, max_length=40)

    @field_validator("departamento_chave", "papel", mode="before")
    @classmethod
    def strip_approval_fields(cls, value):
        return value.strip() if isinstance(value, str) else value


class PermissionOut(BaseModel):
    codigo: str
    descricao: str


class RoleIn(BaseModel):
    chave: str = Field(pattern=r"^[a-z][a-z0-9_-]{1,39}$")
    nome: str = Field(min_length=2, max_length=80)
    descricao: str = Field(default="", max_length=300)
    permissoes: list[str] = Field(default_factory=list, max_length=50)


class RoleOut(ORM):
    id: int
    chave: str
    nome: str
    descricao: str = ""
    permissoes: list[str]
    ativo: bool
    sistema: bool = False


# ── Departamentos ──
class DepartamentoOut(ORM):
    id: int
    chave: str
    nome: str
    icone: Optional[str] = None
    ramal: Optional[str] = None
    email: Optional[str] = None
    horario: Optional[str] = None
    descricao: Optional[str] = None
    sla_horas: Optional[int] = None
    auto_atribuicao: bool = False
    ativo: bool


class DepartamentoCreate(BaseModel):
    chave: str = Field(pattern=r"^[a-z][a-z0-9_-]{1,39}$")
    nome: str = Field(min_length=2, max_length=200)
    icone: Optional[str] = Field(default="🏢", max_length=40)
    ramal: Optional[str] = Field(default=None, max_length=40)
    email: Optional[EmailStr] = None
    horario: Optional[str] = Field(default=None, max_length=200)
    descricao: Optional[str] = Field(default=None, max_length=1000)
    sla_horas: Optional[int] = Field(default=None, ge=1, le=8760)
    auto_atribuicao: bool = False

    @field_validator("nome", mode="before")
    @classmethod
    def strip_department_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("icone", "ramal", "horario", "descricao", mode="before")
    @classmethod
    def clean_create_text(cls, value):
        return _strip_optional(value)

    @field_validator("email", mode="before")
    @classmethod
    def clean_create_email(cls, value):
        cleaned = _strip_optional(value)
        return _normalize_email(cleaned) if cleaned is not None else None


class DepartamentoUpdate(BaseModel):
    nome: Optional[str] = Field(default=None, min_length=2, max_length=200)
    icone: Optional[str] = Field(default=None, max_length=40)
    sla_horas: Optional[int] = Field(default=None, ge=1, le=8760)
    auto_atribuicao: Optional[bool] = None
    ramal: Optional[str] = Field(default=None, max_length=40)
    email: Optional[EmailStr] = None
    horario: Optional[str] = Field(default=None, max_length=200)
    descricao: Optional[str] = Field(default=None, max_length=1000)
    ativo: Optional[bool] = None
    solicitar_aprovacao: bool = False
    motivo: Optional[str] = Field(default=None, max_length=500)

    @field_validator("nome", mode="before")
    @classmethod
    def strip_update_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("icone", "ramal", "horario", "descricao", mode="before")
    @classmethod
    def clean_department_text(cls, value):
        return _strip_optional(value)

    @field_validator("email", mode="before")
    @classmethod
    def clean_department_email(cls, value):
        cleaned = _strip_optional(value)
        return _normalize_email(cleaned) if cleaned is not None else None


class FeriadoIn(BaseModel):
    data: dt.date
    nome: str = Field(min_length=2, max_length=160)
    tipo: HolidayType = "municipal"
    recorrente: bool = False

    @field_validator("nome", mode="before")
    @classmethod
    def strip_holiday_name(cls, value):
        return value.strip() if isinstance(value, str) else value


class FeriadoOut(ORM):
    id: int
    data: dt.date
    nome: str
    tipo: HolidayType
    recorrente: bool
    ativo: bool
    criado_em: UtcDateTime


# ── Protocolos ──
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


# ── Memória Contextual e Snapshots ──
class ShortTermMemoryIn(BaseModel):
    scope_type: MemoryScopeType = "usuario"
    scope_id: Optional[str] = Field(default=None, max_length=80)
    role: Literal["user", "assistant", "system"] = "user"
    conteudo: str = Field(min_length=1, max_length=4000)
    canal: Literal["http", "websocket"] = "http"
    metadata: dict[str, object] = Field(default_factory=dict)


class ShortTermMemoryOut(BaseModel):
    id: str
    role: str
    conteudo: str
    canal: str
    scope_type: str
    scope_id: str
    metadata: dict[str, object] = Field(default_factory=dict)
    criado_em: UtcDateTime


class LongTermMemoryIn(BaseModel):
    scope_type: MemoryScopeType = "usuario"
    scope_id: Optional[str] = Field(default=None, max_length=80)
    categoria: MemoryCategory = "fato"
    titulo: str = Field(min_length=2, max_length=200)
    conteudo: str = Field(min_length=1, max_length=10_000)
    aprovar: bool = True
    metadata: dict[str, object] = Field(default_factory=dict)


class LongTermMemoryOut(ORM):
    id: int
    tenant_key: str
    owner_user_id: int
    departamento_chave: Optional[str] = None
    scope_type: str
    scope_id: str
    protocol_id: Optional[int] = None
    categoria: str
    titulo: str
    conteudo: str
    aprovada: bool = False
    aprovada_por_user_id: Optional[int] = None
    aprovada_por_role: Optional[str] = None
    aprovada_em: Optional[UtcDateTime] = None
    metadata: dict[str, object] = Field(default_factory=dict, validation_alias="metadata_json")
    criado_em: UtcDateTime
    atualizado_em: UtcDateTime


class MemoryAuditItemOut(BaseModel):
    id: int
    tenant_key: str
    owner_user_id: int
    departamento_chave: Optional[str] = None
    scope_type: str
    scope_id: str
    protocol_id: Optional[int] = None
    categoria: str
    titulo: str
    conteudo: str
    aprovada: bool
    aprovada_por_user_id: Optional[int] = None
    aprovada_por_role: Optional[str] = None
    aprovada_em: Optional[UtcDateTime] = None
    embedding_dims: int = 0
    metadata: dict[str, object] = Field(default_factory=dict)
    ativo: bool
    criado_em: UtcDateTime
    atualizado_em: UtcDateTime


class MemoryAuditOut(BaseModel):
    tenant_key: str
    total_memorias: int
    total_globais_aprovadas: int
    total_globais_pendentes: int
    total_individuais: int
    total_snapshots: int
    memorias: list[MemoryAuditItemOut] = Field(default_factory=list)
    snapshots: list["SessionSnapshotOut"] = Field(default_factory=list)


class ChatPipelineIn(BaseModel):
    mensagem: str = Field(min_length=1, max_length=4000)
    scope_type: Literal["usuario", "departamento", "protocolo"] = "usuario"
    scope_id: Optional[str] = Field(default=None, max_length=80)


class MemorySearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    scope_type: Optional[MemoryScopeType] = None
    scope_id: Optional[str] = Field(default=None, max_length=80)
    categoria: Optional[MemoryCategory] = None
    limit: int = Field(default=10, ge=1, le=50)
    min_score: float = Field(default=0.05, ge=0.0, le=1.0)


class MemorySearchHitOut(BaseModel):
    similaridade: float
    memoria: LongTermMemoryOut


class ConsolidarMemoriaIn(BaseModel):
    scope_type: MemoryScopeType = "usuario"
    scope_id: Optional[str] = Field(default=None, max_length=80)
    categoria: MemoryCategory = "decisao"
    titulo: str = Field(min_length=2, max_length=200)
    limpar_curto_prazo: bool = True


class SnapshotCreateIn(BaseModel):
    scope_type: MemoryScopeType = "usuario"
    scope_id: Optional[str] = Field(default=None, max_length=80)
    gatilho: SnapshotTrigger = "manual"
    limpar_curto_prazo: bool = True


class SessionSnapshotOut(ORM):
    id: int
    tenant_key: str
    owner_user_id: Optional[int] = None
    departamento_chave: Optional[str] = None
    scope_type: str
    scope_id: str
    protocol_id: Optional[int] = None
    protocolo_numero: Optional[str] = None
    gatilho: str
    estado_workflow: Optional[str] = None
    resumo: str
    decisoes: list[str] = Field(default_factory=list)
    pendencias: list[str] = Field(default_factory=list)
    proximos_passos: list[str] = Field(default_factory=list)
    total_eventos: int = 0
    criado_em: UtcDateTime


class ContextoRecuperadoOut(BaseModel):
    tenant_key: str
    scope_type: str
    scope_id: str
    ultimo_snapshot: Optional[SessionSnapshotOut] = None
    curto_prazo: list[ShortTermMemoryOut] = Field(default_factory=list)
    longo_prazo: list[MemorySearchHitOut] = Field(default_factory=list)


# ── Chat Direto Interno (DMs e Grupos) ──
class ChatContactOut(BaseModel):
    id: int
    name: str
    email: str
    sector: Optional[str] = None
    sector_key: Optional[str] = None
    sector_icone: Optional[str] = None
    role: str
    role_nome: str = ""
    foto_perfil: Optional[str] = None
    status_presenca: PresenceStatus = "disponivel"
    is_online: bool = False
    online_status: Literal["ONLINE", "OCUPADO", "OFFLINE"] = "OFFLINE"
    last_read_at: Optional[UtcDateTime] = None


class ChatReplyPreviewOut(BaseModel):
    id: int
    sender_user_id: int
    sender_nome: str
    content: str = ""
    deleted: bool = False
    anexos_count: int = 0


class ChatReactionSummaryOut(BaseModel):
    emoji: str
    count: int
    reacted_by_me: bool = False
    user_names: list[str] = Field(default_factory=list)


class ChatAttachmentIn(BaseModel):
    nome_arquivo: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=3, max_length=120)
    conteudo_base64: str = Field(min_length=4, max_length=7_500_000)


class ChatAttachmentOut(ORM):
    id: int
    message_id: int
    nome_arquivo: str
    content_type: str
    tamanho_bytes: int
    criado_em: UtcDateTime


class DirectMessageOut(ORM):
    id: int
    conversation_id: int
    sender_user_id: int
    sender_nome: str
    content: str
    reply_to_message_id: Optional[int] = None
    reply_to: Optional[ChatReplyPreviewOut] = None
    edited_at: Optional[UtcDateTime] = None
    deleted_at: Optional[UtcDateTime] = None
    converted_protocol_numero: Optional[str] = None
    created_at: UtcDateTime
    anexos: list[ChatAttachmentOut] = Field(default_factory=list)
    reactions: list[ChatReactionSummaryOut] = Field(default_factory=list)


class ChatConversationOut(BaseModel):
    id: int
    type: Literal["DIRECT", "GROUP"]
    name: Optional[str] = None
    display_name: str
    created_by_user_id: Optional[int] = None
    participants: list[ChatContactOut] = Field(default_factory=list)
    last_message: Optional[DirectMessageOut] = None
    last_message_at: UtcDateTime
    unread_count: int = 0


class ChatGroupCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    participant_ids: list[int] = Field(min_length=1, max_length=30)

    @field_validator("name", mode="before")
    @classmethod
    def strip_group_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("participant_ids")
    @classmethod
    def unique_participants(cls, value):
        return list(dict.fromkeys(value))


class ChatMessageIn(BaseModel):
    content: str = Field(default="", max_length=4000)
    reply_to_message_id: Optional[int] = Field(default=None, ge=1)
    anexos: list[ChatAttachmentIn] = Field(default_factory=list, max_length=5)

    @field_validator("content", mode="before")
    @classmethod
    def strip_content(cls, value):
        if value is None:
            return ""
        return value.strip() if isinstance(value, str) else value


class ChatMessageEditIn(BaseModel):
    content: str = Field(min_length=1, max_length=4000)

    @field_validator("content", mode="before")
    @classmethod
    def strip_edit_content(cls, value):
        return value.strip() if isinstance(value, str) else value


class ChatReactionToggleIn(BaseModel):
    emoji: str = Field(min_length=1, max_length=16)

    @field_validator("emoji", mode="before")
    @classmethod
    def strip_emoji(cls, value):
        return value.strip() if isinstance(value, str) else value


class ChatGroupUpdateIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)

    @field_validator("name", mode="before")
    @classmethod
    def strip_group_update_name(cls, value):
        return value.strip() if isinstance(value, str) else value


class ChatGroupMembersIn(BaseModel):
    participant_ids: list[int] = Field(min_length=1, max_length=30)

    @field_validator("participant_ids")
    @classmethod
    def unique_group_members(cls, value):
        return list(dict.fromkeys(value))


class ChatMessagePageOut(BaseModel):
    items: list[DirectMessageOut] = Field(default_factory=list)
    has_more: bool = False
    next_before: Optional[int] = None


class ChatConvertProtocolIn(BaseModel):
    message_ids: list[int] = Field(default_factory=list, max_length=50)
    departamento_origem_chave: Optional[str] = None
    departamento_chave: str
    departamento_proximo_chave: Optional[str] = None
    descricao: str = Field(min_length=1, max_length=10_000)
    critico: bool = False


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


class MencaoOut(BaseModel):
    id: int
    protocolo_numero: str
    comentario: str
    autor_nome: str
    created_at: UtcDateTime
    read_at: Optional[UtcDateTime] = None


class MencaoListaOut(BaseModel):
    items: list[MencaoOut]
    unread_count: int


class NotificacaoOut(ORM):
    id: int
    tipo: str
    severidade: NotificationSeverity = "info"
    titulo: str
    mensagem: str
    protocolo_numero: Optional[str] = None
    departamento_chave: Optional[str] = None
    created_at: UtcDateTime
    read_at: Optional[UtcDateTime] = None


class NotificacaoListaOut(BaseModel):
    items: list[NotificacaoOut]
    unread_count: int
    total: int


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


# ── Dashboard ──
class DiaTotal(BaseModel):
    data: str  # YYYY-MM-DD, no fuso configurado
    total: int


class ResumoOut(BaseModel):
    total: int
    por_status: dict[str, int]
    por_departamento: dict[str, int]
    ultimos_7_dias: list[DiaTotal]
    recentes: list[ProtocoloOut]
    atrasados: int
    atrasados_por_departamento: dict[str, int]
    tempo_medio_resolucao_horas: Optional[float] = None
    tempo_medio_por_departamento_horas: dict[str, float] = Field(default_factory=dict)
    csat_media: Optional[float] = None
    csat_total_avaliacoes: int = 0
    csat_taxa_satisfacao: Optional[float] = None
    csat_por_departamento: dict[str, float] = Field(default_factory=dict)
