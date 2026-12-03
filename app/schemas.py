import datetime as dt
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, PlainSerializer, field_validator

Status = Literal["Aberto", "Em andamento", "Resolvido", "Cancelado"]


def _normalize_email(value):
    return value.strip().lower() if isinstance(value, str) else value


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
    password: str

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return _normalize_email(value)


class WSTicketOut(BaseModel):
    ticket: str
    expires_in: int


class TrocarSenhaIn(BaseModel):
    senha_atual: str
    senha_nova: str = Field(min_length=8, max_length=72)


class UsuarioOut(ORM):
    id: int
    nome: str
    email: str
    papel: str
    papel_nome: str = ""
    departamento_chave: Optional[str] = None
    ativo: bool
    permissoes: list[str] = Field(default_factory=list)


class UsuarioIn(BaseModel):
    nome: str
    email: EmailStr
    senha: str = Field(min_length=8, max_length=72)
    papel: str = Field(default="atendente", min_length=2, max_length=40)
    departamento_chave: Optional[str] = None

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return _normalize_email(value)


class UsuarioUpdate(BaseModel):
    nome: Optional[str] = Field(default=None, min_length=1, max_length=200)
    email: Optional[EmailStr] = None
    papel: Optional[str] = Field(default=None, min_length=2, max_length=40)
    departamento_chave: Optional[str] = None
    ativo: Optional[bool] = None

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return _normalize_email(value)


class UsuarioResetSenhaIn(BaseModel):
    senha_nova: str = Field(min_length=8, max_length=72)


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
    ativo: bool


class DepartamentoUpdate(BaseModel):
    sla_horas: Optional[int] = Field(default=None, ge=1, le=8760)


# ── Protocolos ──
class ProtoCreate(BaseModel):
    departamento_origem_chave: Optional[str] = None
    departamento_chave: str
    departamento_proximo_chave: Optional[str] = None
    descricao: str = Field(min_length=1, max_length=10_000)


class ProtoUpdate(BaseModel):
    status: Optional[Status] = None
    descricao: Optional[str] = Field(default=None, max_length=10_000)
    responsavel_user_id: Optional[int] = None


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
    resolvido_em: Optional[UtcDateTime] = None
    status: str
    criado_em: UtcDateTime
    atualizado_em: UtcDateTime


class ProtocoloComentarioIn(BaseModel):
    comentario: str = Field(min_length=1, max_length=5000)
    mencoes_user_ids: list[int] = Field(default_factory=list, max_length=50)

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


class ProtocoloHistoricoOut(ORM):
    id: int
    event: str
    details: dict[str, str | int | None] = Field(default_factory=dict)
    comentario: Optional[str] = None
    actor_id: int
    actor_nome: str
    actor_role: str
    created_at: UtcDateTime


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
