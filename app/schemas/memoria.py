from typing import Literal, Optional

from pydantic import BaseModel, Field

from .common import MemoryCategory, MemoryScopeType, ORM, SnapshotTrigger, UtcDateTime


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
