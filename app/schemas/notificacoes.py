from typing import Optional

from pydantic import BaseModel

from .common import NotificationSeverity, ORM, UtcDateTime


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
