from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from .common import ORM, PresenceStatus, UtcDateTime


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
