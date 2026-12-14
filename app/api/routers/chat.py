"""Chat interno de mensagens diretas (1:1), grupos rápidos, anexos e conversão em protocolo."""
import base64
import binascii
import datetime as dt
from pathlib import Path
import re
from typing import Optional
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer

from ...core.access import protocol_departments
from ...core.config import settings
from ...core.rbac import is_admin_or_master
from ...core.security import require_permission
from ...core.sla import compute_department_sla_due_at
from ...core.workflow import record_history
from ...db.database import get_db
from ...db.documents import utcnow
from ...db.models import (
    ChatConversation,
    ChatParticipant,
    Department,
    DirectMessage,
    DirectMessageAttachment,
    DirectMessageReaction,
    Protocol,
    Role,
    User,
)
from ...schemas import (
    ChatAttachmentIn,
    ChatAttachmentOut,
    ChatContactOut,
    ChatConversationOut,
    ChatConvertProtocolIn,
    ChatGroupCreateIn,
    ChatGroupMembersIn,
    ChatGroupUpdateIn,
    ChatMessageEditIn,
    ChatMessageIn,
    ChatMessagePageOut,
    ChatReactionSummaryOut,
    ChatReactionToggleIn,
    ChatReplyPreviewOut,
    DirectMessageOut,
    ProtocoloOut,
)
from ...services.notifications import notify_department
from ...services.realtime import manager

router = APIRouter(prefix="/chat", tags=["Chat Interno"])
_TZ = ZoneInfo(settings.TIMEZONE)
_BUSY_PRESENCE = frozenset({"em_reuniao", "ausente", "volto_ja", "horario_almoco"})
_MAX_CHAT_ATTACHMENT_BYTES = 5 * 1024 * 1024  # 5 MB por arquivo
_ALLOWED_CHAT_ATTACHMENT_TYPES = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "text/plain": ".txt",
    "text/csv": ".csv",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
}
_INLINE_PREVIEW_TYPES = frozenset({
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
})
_OOXML_TYPES = frozenset({
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
})


def _sanitize_chat_filename(raw_name: str, default_ext: str) -> str:
    name = Path((raw_name or "").replace("\\", "/")).name
    name = re.sub(r'[\x00-\x1f"\\/:*?<>|]+', "_", name).strip(". ")
    if not name:
        return f"anexo{default_ext}"
    return name[:200]


def _validate_chat_magic_bytes(content_type: str, data: bytes) -> bool:
    if content_type == "application/pdf":
        return data.startswith(b"%PDF-")
    if content_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type in {"image/jpeg", "image/jpg"}:
        return data.startswith(b"\xff\xd8\xff")
    if content_type == "image/webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if content_type == "image/gif":
        return data.startswith((b"GIF87a", b"GIF89a"))
    if content_type in _OOXML_TYPES:
        return data.startswith(b"PK\x03\x04")
    if content_type in {"text/plain", "text/csv"}:
        if b"\x00" in data[:8192]:
            return False
        try:
            data[:65536].decode("utf-8")
            return True
        except UnicodeDecodeError:
            return False
    return False


def _decode_chat_attachment(anexo: ChatAttachmentIn) -> tuple[str, str, bytes]:
    ctype = (anexo.content_type or "").split(";")[0].strip().lower()
    if ctype == "image/jpg":
        ctype = "image/jpeg"
    if ctype not in _ALLOWED_CHAT_ATTACHMENT_TYPES:
        raise HTTPException(
            400,
            "Tipo de arquivo não permitido no chat. Envie PDF, imagens (PNG, JPG, WebP, GIF), TXT, CSV ou documentos Office (DOCX, XLSX, PPTX).",
        )
    raw_b64 = anexo.conteudo_base64.strip()
    if "," in raw_b64 and raw_b64.lower().startswith("data:"):
        raw_b64 = raw_b64.split(",", 1)[1]
    try:
        data = base64.b64decode(raw_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(400, "Conteúdo do anexo inválido (base64 corrompido).") from exc
    if not data:
        raise HTTPException(400, "O arquivo anexado está vazio.")
    if len(data) > _MAX_CHAT_ATTACHMENT_BYTES:
        raise HTTPException(400, "Cada arquivo pode ter no máximo 5 MB.")
    if not _validate_chat_magic_bytes(ctype, data):
        raise HTTPException(
            400,
            "O conteúdo do arquivo não corresponde ao formato informado.",
        )
    filename = _sanitize_chat_filename(anexo.nome_arquivo, _ALLOWED_CHAT_ATTACHMENT_TYPES[ctype])
    return filename, ctype, data


def _load_attachments_by_message(db, message_ids: list[int]) -> dict[int, list[ChatAttachmentOut]]:
    if not message_ids:
        return {}
    rows = list(db.scalars(
        select(DirectMessageAttachment)
        .options(defer(DirectMessageAttachment.conteudo))
        .where(DirectMessageAttachment.message_id.in_(message_ids))
        .order_by(DirectMessageAttachment.id.asc())
    ))
    grouped: dict[int, list[ChatAttachmentOut]] = {}
    for item in rows:
        grouped.setdefault(item.message_id, []).append(ChatAttachmentOut.model_validate(item))
    return grouped


def _load_replies_by_message(
    db,
    messages: list[DirectMessage],
) -> dict[int, ChatReplyPreviewOut]:
    reply_ids = list({
        msg.reply_to_message_id
        for msg in messages
        if msg.reply_to_message_id is not None
    })
    if not reply_ids:
        return {}
    reply_rows = list(db.scalars(
        select(DirectMessage).where(DirectMessage.id.in_(reply_ids))
    ))
    att_counts = dict(
        db.execute(
            select(DirectMessageAttachment.message_id, func.count(DirectMessageAttachment.id))
            .where(DirectMessageAttachment.message_id.in_(reply_ids))
            .group_by(DirectMessageAttachment.message_id)
        ).all()
    )
    previews: dict[int, ChatReplyPreviewOut] = {}
    for row in reply_rows:
        deleted = row.deleted_at is not None
        previews[row.id] = ChatReplyPreviewOut(
            id=row.id,
            sender_user_id=row.sender_user_id,
            sender_nome=row.sender_nome,
            content="" if deleted else (row.content or "")[:180],
            deleted=deleted,
            anexos_count=0 if deleted else int(att_counts.get(row.id, 0)),
        )
    return previews


def _load_reactions_raw(
    db,
    message_ids: list[int],
) -> dict[int, list[dict]]:
    if not message_ids:
        return {}
    rows = db.execute(
        select(
            DirectMessageReaction.message_id,
            DirectMessageReaction.emoji,
            DirectMessageReaction.user_id,
            User.nome,
        )
        .join(User, User.id == DirectMessageReaction.user_id)
        .where(DirectMessageReaction.message_id.in_(message_ids))
        .order_by(DirectMessageReaction.id.asc())
    ).all()
    grouped: dict[int, dict[str, dict]] = {}
    for msg_id, emoji, uid, uname in rows:
        bucket = grouped.setdefault(msg_id, {}).setdefault(
            emoji, {"emoji": emoji, "user_ids": [], "user_names": []}
        )
        bucket["user_ids"].append(uid)
        bucket["user_names"].append(uname)
    return {
        msg_id: [
            {
                "emoji": item["emoji"],
                "count": len(item["user_ids"]),
                "user_ids": item["user_ids"],
                "user_names": item["user_names"],
            }
            for item in emoji_map.values()
        ]
        for msg_id, emoji_map in grouped.items()
    }


def _to_reaction_summaries(
    raw_items: list[dict],
    current_user_id: int | None = None,
) -> list[ChatReactionSummaryOut]:
    return [
        ChatReactionSummaryOut(
            emoji=item["emoji"],
            count=item["count"],
            reacted_by_me=bool(current_user_id and current_user_id in item["user_ids"]),
            user_names=item["user_names"],
        )
        for item in raw_items
    ]


def _serialize_message(
    msg: DirectMessage,
    anexos: list[ChatAttachmentOut] | None = None,
    *,
    reply_to: ChatReplyPreviewOut | None = None,
    reactions: list[ChatReactionSummaryOut] | None = None,
) -> DirectMessageOut:
    out = DirectMessageOut.model_validate(msg)
    if anexos is not None:
        out.anexos = anexos
    if reply_to is not None:
        out.reply_to = reply_to
    if reactions is not None:
        out.reactions = reactions
    return out


def serialize_message_for_ws(
    db,
    msg: DirectMessage,
    saved_attachments: list[DirectMessageAttachment] | None = None,
) -> DirectMessageOut:
    anexos = [ChatAttachmentOut.model_validate(item) for item in (saved_attachments or [])]
    replies = _load_replies_by_message(db, [msg])
    return _serialize_message(
        msg,
        anexos,
        reply_to=replies.get(msg.reply_to_message_id) if msg.reply_to_message_id else None,
        reactions=[],
    )


def get_conversation_participant_ids(
    db,
    *,
    conversation_id: int,
    user_id: int,
    tenant_key: str = "default",
) -> list[int]:
    conv = db.scalar(
        select(ChatConversation).where(
            ChatConversation.id == conversation_id,
            ChatConversation.tenant_key == (tenant_key or "default"),
        )
    )
    if not conv:
        return []
    ids = list(
        db.scalars(
            select(ChatParticipant.user_id).where(ChatParticipant.conversation_id == conv.id)
        )
    )
    return ids if user_id in ids else []


def _tenant(user: dict) -> str:
    return user.get("tenant_key") or "default"


def _internal_chat_role_keys(db) -> set[str]:
    roles = list(db.scalars(select(Role).where(Role.ativo.is_(True))))
    return {
        role.chave
        for role in roles
        if "chat:internal_access" in set(role.permissoes or [])
    }


def _compute_online_status(user_id: int, status_presenca: str | None) -> tuple[bool, str]:
    online = manager.is_user_online(user_id)
    if not online:
        return False, "OFFLINE"
    if status_presenca in _BUSY_PRESENCE:
        return True, "OCUPADO"
    return True, "ONLINE"


def _build_contact(
    user: User,
    deptos_by_key: dict[str, Department],
    roles_by_key: dict[str, Role],
    *,
    last_read_at: dt.datetime | None = None,
) -> ChatContactOut:
    dept = deptos_by_key.get(user.departamento_chave) if user.departamento_chave else None
    role = roles_by_key.get(user.papel)
    is_online, online_status = _compute_online_status(user.id, user.status_presenca)
    return ChatContactOut(
        id=user.id,
        name=user.nome,
        email=user.email,
        sector=dept.nome if dept else user.departamento_chave,
        sector_key=user.departamento_chave,
        sector_icone=dept.icone if dept else None,
        role=user.papel,
        role_nome=role.nome if role else user.papel,
        foto_perfil=user.foto_perfil,
        status_presenca=user.status_presenca or "disponivel",
        is_online=is_online,
        online_status=online_status,
        last_read_at=last_read_at,
    )


def _hydrate_conversation(
    db,
    conv: ChatConversation,
    current_user_id: int,
    *,
    deptos_by_key: dict[str, Department],
    roles_by_key: dict[str, Role],
) -> ChatConversationOut:
    participants_rows = list(db.scalars(
        select(ChatParticipant)
        .where(ChatParticipant.conversation_id == conv.id)
        .order_by(ChatParticipant.id.asc())
    ))
    user_ids = [row.user_id for row in participants_rows]
    read_by_uid = {row.user_id: row.last_read_at for row in participants_rows}
    users_by_id = {
        u.id: u
        for u in db.scalars(select(User).where(User.id.in_(user_ids)))
    } if user_ids else {}

    contacts = [
        _build_contact(
            users_by_id[uid],
            deptos_by_key,
            roles_by_key,
            last_read_at=read_by_uid.get(uid),
        )
        for uid in user_ids
        if uid in users_by_id
    ]

    last_msg = db.scalar(
        select(DirectMessage)
        .where(DirectMessage.conversation_id == conv.id)
        .order_by(DirectMessage.created_at.desc(), DirectMessage.id.desc())
        .limit(1)
    )

    my_part = next((row for row in participants_rows if row.user_id == current_user_id), None)
    unread_conditions = [
        DirectMessage.conversation_id == conv.id,
        DirectMessage.sender_user_id != current_user_id,
        DirectMessage.deleted_at.is_(None),
    ]
    if my_part and my_part.last_read_at is not None:
        unread_conditions.append(DirectMessage.created_at > my_part.last_read_at)
    unread_count = db.scalar(
        select(func.count()).select_from(DirectMessage).where(*unread_conditions)
    ) or 0

    if conv.type == "GROUP":
        display_name = conv.name or "Grupo interno"
    else:
        other = next((c for c in contacts if c.id != current_user_id), None)
        display_name = other.name if other else "Conversa direta"

    last_msg_out = None
    if last_msg:
        last_anexos = _load_attachments_by_message(db, [last_msg.id]).get(last_msg.id, [])
        last_msg_out = _serialize_message(last_msg, last_anexos)

    return ChatConversationOut(
        id=conv.id,
        type=conv.type,
        name=conv.name,
        display_name=display_name,
        created_by_user_id=conv.created_by_user_id,
        participants=contacts,
        last_message=last_msg_out,
        last_message_at=conv.last_message_at,
        unread_count=unread_count,
    )


def persist_direct_message(
    db,
    *,
    sender_user: dict,
    conversation_id: int,
    content: str,
    anexos: list[tuple[str, str, bytes]] | None = None,
    reply_to_message_id: int | None = None,
) -> tuple[DirectMessage, list[DirectMessageAttachment], list[int]]:
    """Valida participação, salva mensagem e anexos em direct_messages e retorna participantes."""
    cleaned = (content or "").strip()
    decoded_anexos = anexos or []
    if not cleaned and not decoded_anexos:
        raise HTTPException(422, "Informe uma mensagem ou anexe ao menos um arquivo.")
    if len(cleaned) > 4000:
        raise HTTPException(422, "A mensagem excede o limite de 4000 caracteres.")

    tenant = _tenant(sender_user)
    conv = db.scalar(
        select(ChatConversation).where(
            ChatConversation.id == conversation_id,
            ChatConversation.tenant_key == tenant,
        )
    )
    if not conv:
        raise HTTPException(404, "Conversa não encontrada.")

    participants = list(db.scalars(
        select(ChatParticipant).where(ChatParticipant.conversation_id == conv.id)
    ))
    my_part = next((p for p in participants if p.user_id == sender_user["id"]), None)
    if not my_part:
        raise HTTPException(403, "Você não é participante desta conversa.")

    valid_reply_id = None
    if reply_to_message_id is not None:
        target_reply = db.scalar(
            select(DirectMessage.id).where(
                DirectMessage.id == reply_to_message_id,
                DirectMessage.conversation_id == conv.id,
            )
        )
        if not target_reply:
            raise HTTPException(404, "Mensagem citada não encontrada nesta conversa.")
        valid_reply_id = target_reply

    agora = utcnow()
    msg = DirectMessage(
        conversation_id=conv.id,
        sender_user_id=sender_user["id"],
        sender_nome=sender_user["nome"],
        content=cleaned,
        reply_to_message_id=valid_reply_id,
        created_at=agora,
    )
    db.add(msg)
    db.flush()

    saved_attachments: list[DirectMessageAttachment] = []
    for filename, ctype, data in decoded_anexos:
        att = DirectMessageAttachment(
            conversation_id=conv.id,
            message_id=msg.id,
            nome_arquivo=filename,
            content_type=ctype,
            tamanho_bytes=len(data),
            conteudo=data,
            criado_por_user_id=sender_user["id"],
            criado_em=agora,
        )
        db.add(att)
        saved_attachments.append(att)

    conv.last_message_at = agora
    my_part.last_read_at = agora
    db.commit()
    db.refresh(msg)
    for att in saved_attachments:
        db.refresh(att)
    return msg, saved_attachments, [p.user_id for p in participants]


@router.get("/contacts", response_model=list[ChatContactOut])
def buscar_contatos(
    q: Optional[str] = Query(default=None, max_length=100),
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    allowed_roles = _internal_chat_role_keys(db)
    if not allowed_roles:
        return []

    tenant = _tenant(user)
    deptos = list(db.scalars(select(Department)))
    deptos_by_key = {d.chave: d for d in deptos}
    roles_by_key = {r.chave: r for r in db.scalars(select(Role))}

    conditions = [
        User.ativo.is_(True),
        User.tenant_key == tenant,
        User.id != user["id"],
        User.papel.in_(allowed_roles),
    ]

    if q and q.strip():
        termo = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{termo}%"
        matching_dept_keys = [
            d.chave
            for d in deptos
            if q.strip().casefold() in d.nome.casefold()
            or q.strip().casefold() in d.chave.casefold()
        ]
        search_branches = [
            User.nome.ilike(pattern, escape="\\"),
            User.email.ilike(pattern, escape="\\"),
            User.departamento_chave.ilike(pattern, escape="\\"),
        ]
        if matching_dept_keys:
            search_branches.append(User.departamento_chave.in_(matching_dept_keys))
        conditions.append(or_(*search_branches))

    users = list(db.scalars(select(User).where(*conditions).order_by(User.nome.asc())))
    contacts = [_build_contact(u, deptos_by_key, roles_by_key) for u in users]
    # Online primeiro, depois ocupado, depois offline
    rank = {"ONLINE": 0, "OCUPADO": 1, "OFFLINE": 2}
    contacts.sort(key=lambda c: (rank.get(c.online_status, 9), c.name.casefold()))
    return contacts


@router.post("/direct/{target_user_id}", response_model=ChatConversationOut)
def abrir_ou_criar_dm(
    target_user_id: int,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    if target_user_id == user["id"]:
        raise HTTPException(400, "Não é possível iniciar conversa direta consigo mesmo.")

    tenant = _tenant(user)
    allowed_roles = _internal_chat_role_keys(db)
    target = db.scalar(
        select(User).where(
            User.id == target_user_id,
            User.ativo.is_(True),
            User.tenant_key == tenant,
            User.papel.in_(allowed_roles),
        )
    )
    if not target:
        raise HTTPException(404, "Contato não encontrado ou indisponível no chat interno.")

    low, high = sorted((user["id"], target.id))
    dm_key = f"{tenant}:{low}:{high}"

    conv = db.scalar(
        select(ChatConversation).where(ChatConversation.dm_key == dm_key)
    )
    if not conv:
        agora = utcnow()
        conv = ChatConversation(
            tenant_key=tenant,
            type="DIRECT",
            dm_key=dm_key,
            name=None,
            created_by_user_id=user["id"],
            created_at=agora,
            last_message_at=agora,
        )
        db.add(conv)
        try:
            db.flush()
            db.add(ChatParticipant(
                conversation_id=conv.id,
                user_id=user["id"],
                joined_at=agora,
                last_read_at=agora,
            ))
            db.add(ChatParticipant(
                conversation_id=conv.id,
                user_id=target.id,
                joined_at=agora,
                last_read_at=None,
            ))
            db.commit()
        except IntegrityError:
            db.rollback()
            conv = db.scalar(
                select(ChatConversation).where(ChatConversation.dm_key == dm_key)
            )
            if not conv:
                raise HTTPException(500, "Não foi possível abrir a conversa direta.")

    deptos_by_key = {d.chave: d for d in db.scalars(select(Department))}
    roles_by_key = {r.chave: r for r in db.scalars(select(Role))}
    return _hydrate_conversation(
        db, conv, user["id"], deptos_by_key=deptos_by_key, roles_by_key=roles_by_key
    )


@router.post("/groups", status_code=201, response_model=ChatConversationOut)
def criar_grupo_rapido(
    body: ChatGroupCreateIn,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    tenant = _tenant(user)
    allowed_roles = _internal_chat_role_keys(db)
    member_ids = list(dict.fromkeys([user["id"], *body.participant_ids]))
    if len(member_ids) < 2:
        raise HTTPException(400, "Selecione ao menos um participante além de você.")

    valid_users = list(db.scalars(
        select(User).where(
            User.id.in_(member_ids),
            User.ativo.is_(True),
            User.tenant_key == tenant,
            User.papel.in_(allowed_roles),
        )
    ))
    if len(valid_users) != len(member_ids):
        raise HTTPException(400, "Um ou mais participantes são inválidos ou não pertencem à equipe interna.")

    agora = utcnow()
    conv = ChatConversation(
        tenant_key=tenant,
        type="GROUP",
        dm_key=None,
        name=body.name,
        created_by_user_id=user["id"],
        created_at=agora,
        last_message_at=agora,
    )
    db.add(conv)
    db.flush()
    for uid in member_ids:
        db.add(ChatParticipant(
            conversation_id=conv.id,
            user_id=uid,
            joined_at=agora,
            last_read_at=agora if uid == user["id"] else None,
        ))
    db.commit()

    deptos_by_key = {d.chave: d for d in db.scalars(select(Department))}
    roles_by_key = {r.chave: r for r in db.scalars(select(Role))}
    return _hydrate_conversation(
        db, conv, user["id"], deptos_by_key=deptos_by_key, roles_by_key=roles_by_key
    )


@router.get("/conversations", response_model=list[ChatConversationOut])
def listar_conversas(
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    tenant = _tenant(user)
    convs = list(db.scalars(
        select(ChatConversation)
        .join(ChatParticipant, ChatParticipant.conversation_id == ChatConversation.id)
        .where(
            ChatParticipant.user_id == user["id"],
            ChatConversation.tenant_key == tenant,
        )
        .order_by(ChatConversation.last_message_at.desc(), ChatConversation.id.desc())
    ))
    if not convs:
        return []
    deptos_by_key = {d.chave: d for d in db.scalars(select(Department))}
    roles_by_key = {r.chave: r for r in db.scalars(select(Role))}
    return [
        _hydrate_conversation(
            db, conv, user["id"], deptos_by_key=deptos_by_key, roles_by_key=roles_by_key
        )
        for conv in convs
    ]


@router.get("/conversations/{conversation_id}/messages", response_model=ChatMessagePageOut)
def listar_mensagens(
    conversation_id: int,
    limit: int = Query(50, ge=1, le=100),
    before: Optional[int] = Query(default=None, ge=1),
    q: Optional[str] = Query(default=None, max_length=100),
    somente_anexos: bool = False,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    tenant = _tenant(user)
    participant = db.scalar(
        select(ChatParticipant)
        .join(ChatConversation, ChatConversation.id == ChatParticipant.conversation_id)
        .where(
            ChatConversation.id == conversation_id,
            ChatConversation.tenant_key == tenant,
            ChatParticipant.user_id == user["id"],
        )
    )
    if not participant:
        raise HTTPException(404, "Conversa não encontrada.")

    conditions = [DirectMessage.conversation_id == conversation_id]
    if before is not None:
        conditions.append(DirectMessage.id < before)
    if somente_anexos:
        conditions.append(DirectMessage.deleted_at.is_(None))
        conditions.append(
            DirectMessage.id.in_(
                select(DirectMessageAttachment.message_id).where(
                    DirectMessageAttachment.conversation_id == conversation_id
                )
            )
        )
    if q and q.strip():
        termo = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{termo}%"
        conditions.append(DirectMessage.deleted_at.is_(None))
        conditions.append(
            or_(
                DirectMessage.content.ilike(pattern, escape="\\"),
                DirectMessage.id.in_(
                    select(DirectMessageAttachment.message_id).where(
                        DirectMessageAttachment.conversation_id == conversation_id,
                        DirectMessageAttachment.nome_arquivo.ilike(pattern, escape="\\"),
                    )
                ),
            )
        )

    rows = list(db.scalars(
        select(DirectMessage)
        .where(*conditions)
        .order_by(DirectMessage.id.desc())
        .limit(limit + 1)
    ))
    has_more = len(rows) > limit
    page_rows = list(reversed(rows[:limit]))
    next_before = page_rows[0].id if has_more and page_rows else None
    msg_ids = [item.id for item in page_rows]
    anexos_by_msg = _load_attachments_by_message(db, msg_ids)
    replies_by_id = _load_replies_by_message(db, page_rows)
    reactions_raw_by_msg = _load_reactions_raw(db, msg_ids)
    return ChatMessagePageOut(
        items=[
            _serialize_message(
                item,
                anexos_by_msg.get(item.id, []),
                reply_to=(
                    replies_by_id.get(item.reply_to_message_id)
                    if item.reply_to_message_id
                    else None
                ),
                reactions=_to_reaction_summaries(
                    reactions_raw_by_msg.get(item.id, []),
                    user["id"],
                ),
            )
            for item in page_rows
        ],
        has_more=has_more,
        next_before=next_before,
    )


@router.get("/conversations/{conversation_id}/attachments/{attachment_id}")
def baixar_anexo_chat(
    conversation_id: int,
    attachment_id: int,
    download: bool = False,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    tenant = _tenant(user)
    participant = db.scalar(
        select(ChatParticipant)
        .join(ChatConversation, ChatConversation.id == ChatParticipant.conversation_id)
        .where(
            ChatConversation.id == conversation_id,
            ChatConversation.tenant_key == tenant,
            ChatParticipant.user_id == user["id"],
        )
    )
    if not participant:
        raise HTTPException(404, "Conversa não encontrada.")

    anexo = db.scalar(
        select(DirectMessageAttachment).where(
            DirectMessageAttachment.id == attachment_id,
            DirectMessageAttachment.conversation_id == conversation_id,
        )
    )
    if not anexo:
        raise HTTPException(404, "Anexo não encontrado.")

    can_inline = anexo.content_type in _INLINE_PREVIEW_TYPES
    disposition = "inline" if (not download and can_inline) else "attachment"
    safe_name = _sanitize_chat_filename(anexo.nome_arquivo, "")
    ascii_name = safe_name.encode("ascii", "ignore").decode("ascii").strip() or "anexo"
    return Response(
        content=anexo.conteudo,
        media_type=anexo.content_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": (
                f'{disposition}; filename="{ascii_name}"; '
                f"filename*=UTF-8''{quote(safe_name, safe='')}"
            ),
            "Content-Security-Policy": "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; sandbox",
            "Cache-Control": "private, max-age=300",
        },
    )


@router.post(
    "/conversations/{conversation_id}/messages",
    status_code=201,
    response_model=DirectMessageOut,
)
def enviar_mensagem_rest(
    conversation_id: int,
    body: ChatMessageIn,
    background: BackgroundTasks,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    decoded_attachments = [
        _decode_chat_attachment(anexo)
        for anexo in body.anexos
    ]
    msg, saved_attachments, participant_ids = persist_direct_message(
        db,
        sender_user=user,
        conversation_id=conversation_id,
        content=body.content,
        anexos=decoded_attachments,
        reply_to_message_id=body.reply_to_message_id,
    )
    msg_out = serialize_message_for_ws(db, msg, saved_attachments)
    background.add_task(
        manager.send_to_users,
        participant_ids,
        {
            "tipo": "dm_message",
            "type": "dm_message",
            "conversation_id": conversation_id,
            "message": msg_out.model_dump(mode="json"),
        },
    )
    return msg_out


@router.patch(
    "/conversations/{conversation_id}/messages/{message_id}",
    response_model=DirectMessageOut,
)
def editar_mensagem(
    conversation_id: int,
    message_id: int,
    body: ChatMessageEditIn,
    background: BackgroundTasks,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    tenant = _tenant(user)
    participant_ids = get_conversation_participant_ids(
        db, conversation_id=conversation_id, user_id=user["id"], tenant_key=tenant
    )
    if not participant_ids:
        raise HTTPException(404, "Conversa não encontrada.")

    msg = db.scalar(
        select(DirectMessage).where(
            DirectMessage.id == message_id,
            DirectMessage.conversation_id == conversation_id,
        )
    )
    if not msg:
        raise HTTPException(404, "Mensagem não encontrada.")
    if msg.sender_user_id != user["id"]:
        raise HTTPException(403, "Você só pode editar suas próprias mensagens.")
    if msg.deleted_at is not None:
        raise HTTPException(409, "Não é possível editar uma mensagem apagada.")
    if not body.content:
        raise HTTPException(422, "O texto da mensagem não pode ficar vazio.")

    msg.content = body.content
    msg.edited_at = utcnow()
    db.commit()
    db.refresh(msg)

    anexos = _load_attachments_by_message(db, [msg.id]).get(msg.id, [])
    replies = _load_replies_by_message(db, [msg])
    reactions_raw = _load_reactions_raw(db, [msg.id]).get(msg.id, [])
    msg_out = _serialize_message(
        msg,
        anexos,
        reply_to=replies.get(msg.reply_to_message_id) if msg.reply_to_message_id else None,
        reactions=_to_reaction_summaries(reactions_raw, user["id"]),
    )
    background.add_task(
        manager.send_to_users,
        participant_ids,
        {
            "tipo": "dm_edited",
            "type": "dm_edited",
            "conversation_id": conversation_id,
            "message": msg_out.model_dump(mode="json"),
        },
    )
    return msg_out


@router.delete(
    "/conversations/{conversation_id}/messages/{message_id}",
    response_model=DirectMessageOut,
)
def apagar_mensagem(
    conversation_id: int,
    message_id: int,
    background: BackgroundTasks,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    tenant = _tenant(user)
    participant_ids = get_conversation_participant_ids(
        db, conversation_id=conversation_id, user_id=user["id"], tenant_key=tenant
    )
    if not participant_ids:
        raise HTTPException(404, "Conversa não encontrada.")

    msg = db.scalar(
        select(DirectMessage).where(
            DirectMessage.id == message_id,
            DirectMessage.conversation_id == conversation_id,
        )
    )
    if not msg:
        raise HTTPException(404, "Mensagem não encontrada.")
    if msg.sender_user_id != user["id"] and not is_admin_or_master(user):
        raise HTTPException(403, "Você não tem permissão para apagar esta mensagem.")

    if msg.deleted_at is None:
        msg.deleted_at = utcnow()
        msg.content = ""
        db.execute(
            delete(DirectMessageAttachment).where(DirectMessageAttachment.message_id == msg.id)
        )
        db.execute(
            delete(DirectMessageReaction).where(DirectMessageReaction.message_id == msg.id)
        )
        db.commit()
        db.refresh(msg)

    msg_out = _serialize_message(msg, [], reply_to=None, reactions=[])
    background.add_task(
        manager.send_to_users,
        participant_ids,
        {
            "tipo": "dm_deleted",
            "type": "dm_deleted",
            "conversation_id": conversation_id,
            "message_id": msg.id,
            "message": msg_out.model_dump(mode="json"),
        },
    )
    return msg_out


@router.post(
    "/conversations/{conversation_id}/messages/{message_id}/reactions",
    response_model=list[ChatReactionSummaryOut],
)
def alternar_reacao(
    conversation_id: int,
    message_id: int,
    body: ChatReactionToggleIn,
    background: BackgroundTasks,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    tenant = _tenant(user)
    participant_ids = get_conversation_participant_ids(
        db, conversation_id=conversation_id, user_id=user["id"], tenant_key=tenant
    )
    if not participant_ids:
        raise HTTPException(404, "Conversa não encontrada.")

    msg = db.scalar(
        select(DirectMessage).where(
            DirectMessage.id == message_id,
            DirectMessage.conversation_id == conversation_id,
        )
    )
    if not msg:
        raise HTTPException(404, "Mensagem não encontrada.")
    if msg.deleted_at is not None:
        raise HTTPException(409, "Não é possível reagir a uma mensagem apagada.")

    existing = db.scalar(
        select(DirectMessageReaction).where(
            DirectMessageReaction.message_id == msg.id,
            DirectMessageReaction.user_id == user["id"],
            DirectMessageReaction.emoji == body.emoji,
        )
    )
    if existing:
        db.delete(existing)
    else:
        distinct_emojis = db.scalar(
            select(func.count(func.distinct(DirectMessageReaction.emoji))).where(
                DirectMessageReaction.message_id == msg.id
            )
        ) or 0
        emoji_already_present = db.scalar(
            select(DirectMessageReaction.id).where(
                DirectMessageReaction.message_id == msg.id,
                DirectMessageReaction.emoji == body.emoji,
            )
        )
        if not emoji_already_present and distinct_emojis >= 12:
            raise HTTPException(400, "Limite de 12 reações diferentes por mensagem atingido.")
        db.add(
            DirectMessageReaction(
                message_id=msg.id,
                user_id=user["id"],
                emoji=body.emoji,
                created_at=utcnow(),
            )
        )
    db.commit()

    raw_reactions = _load_reactions_raw(db, [msg.id]).get(msg.id, [])
    background.add_task(
        manager.send_to_users,
        participant_ids,
        {
            "tipo": "dm_reaction",
            "type": "dm_reaction",
            "conversation_id": conversation_id,
            "message_id": msg.id,
            "reactions": raw_reactions,
        },
    )
    return _to_reaction_summaries(raw_reactions, user["id"])


@router.patch("/groups/{conversation_id}", response_model=ChatConversationOut)
def renomear_grupo(
    conversation_id: int,
    body: ChatGroupUpdateIn,
    background: BackgroundTasks,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    tenant = _tenant(user)
    conv = db.scalar(
        select(ChatConversation)
        .join(ChatParticipant, ChatParticipant.conversation_id == ChatConversation.id)
        .where(
            ChatConversation.id == conversation_id,
            ChatConversation.tenant_key == tenant,
            ChatConversation.type == "GROUP",
            ChatParticipant.user_id == user["id"],
        )
    )
    if not conv:
        raise HTTPException(404, "Grupo não encontrado.")

    conv.name = body.name
    db.commit()

    participant_ids = list(
        db.scalars(select(ChatParticipant.user_id).where(ChatParticipant.conversation_id == conv.id))
    )
    background.add_task(
        manager.send_to_users,
        participant_ids,
        {
            "tipo": "chat_group_updated",
            "type": "chat_group_updated",
            "conversation_id": conv.id,
            "action": "renamed",
            "name": conv.name,
        },
    )
    deptos_by_key = {d.chave: d for d in db.scalars(select(Department))}
    roles_by_key = {r.chave: r for r in db.scalars(select(Role))}
    return _hydrate_conversation(
        db, conv, user["id"], deptos_by_key=deptos_by_key, roles_by_key=roles_by_key
    )


@router.post("/groups/{conversation_id}/members", response_model=ChatConversationOut)
def adicionar_membros_grupo(
    conversation_id: int,
    body: ChatGroupMembersIn,
    background: BackgroundTasks,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    tenant = _tenant(user)
    conv = db.scalar(
        select(ChatConversation)
        .join(ChatParticipant, ChatParticipant.conversation_id == ChatConversation.id)
        .where(
            ChatConversation.id == conversation_id,
            ChatConversation.tenant_key == tenant,
            ChatConversation.type == "GROUP",
            ChatParticipant.user_id == user["id"],
        )
    )
    if not conv:
        raise HTTPException(404, "Grupo não encontrado.")

    allowed_roles = _internal_chat_role_keys(db)
    valid_users = list(db.scalars(
        select(User).where(
            User.id.in_(body.participant_ids),
            User.ativo.is_(True),
            User.tenant_key == tenant,
            User.papel.in_(allowed_roles),
        )
    ))
    if len(valid_users) != len(body.participant_ids):
        raise HTTPException(400, "Um ou mais participantes são inválidos ou não pertencem à equipe interna.")

    existing_ids = set(
        db.scalars(select(ChatParticipant.user_id).where(ChatParticipant.conversation_id == conv.id))
    )
    agora = utcnow()
    for uid in body.participant_ids:
        if uid not in existing_ids:
            db.add(
                ChatParticipant(
                    conversation_id=conv.id,
                    user_id=uid,
                    joined_at=agora,
                    last_read_at=None,
                )
            )
            existing_ids.add(uid)
    db.commit()

    background.add_task(
        manager.send_to_users,
        list(existing_ids),
        {
            "tipo": "chat_group_updated",
            "type": "chat_group_updated",
            "conversation_id": conv.id,
            "action": "members_added",
        },
    )
    deptos_by_key = {d.chave: d for d in db.scalars(select(Department))}
    roles_by_key = {r.chave: r for r in db.scalars(select(Role))}
    return _hydrate_conversation(
        db, conv, user["id"], deptos_by_key=deptos_by_key, roles_by_key=roles_by_key
    )


def _remove_group_member(
    db,
    *,
    conversation_id: int,
    member_user_id: int,
    actor: dict,
    background: BackgroundTasks,
) -> dict:
    tenant = _tenant(actor)
    conv = db.scalar(
        select(ChatConversation)
        .join(ChatParticipant, ChatParticipant.conversation_id == ChatConversation.id)
        .where(
            ChatConversation.id == conversation_id,
            ChatConversation.tenant_key == tenant,
            ChatConversation.type == "GROUP",
            ChatParticipant.user_id == actor["id"],
        )
    )
    if not conv:
        raise HTTPException(404, "Grupo não encontrado.")

    is_self = member_user_id == actor["id"]
    if not is_self and conv.created_by_user_id != actor["id"] and not is_admin_or_master(actor):
        raise HTTPException(403, "Somente o criador do grupo ou um administrador pode remover outros membros.")

    target_part = db.scalar(
        select(ChatParticipant).where(
            ChatParticipant.conversation_id == conv.id,
            ChatParticipant.user_id == member_user_id,
        )
    )
    if not target_part:
        raise HTTPException(404, "Participante não encontrado neste grupo.")

    notify_ids = list(
        db.scalars(select(ChatParticipant.user_id).where(ChatParticipant.conversation_id == conv.id))
    )
    db.delete(target_part)
    db.flush()

    remaining_count = db.scalar(
        select(func.count()).select_from(ChatParticipant).where(ChatParticipant.conversation_id == conv.id)
    ) or 0
    if remaining_count == 0:
        db.delete(conv)
    db.commit()

    background.add_task(
        manager.send_to_users,
        notify_ids,
        {
            "tipo": "chat_group_updated",
            "type": "chat_group_updated",
            "conversation_id": conversation_id,
            "action": "member_removed",
            "removed_user_id": member_user_id,
        },
    )
    return {"ok": True, "removed_user_id": member_user_id, "remaining_members": remaining_count}


@router.delete("/groups/{conversation_id}/members/{member_user_id}")
def remover_membro_grupo(
    conversation_id: int,
    member_user_id: int,
    background: BackgroundTasks,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    return _remove_group_member(
        db,
        conversation_id=conversation_id,
        member_user_id=member_user_id,
        actor=user,
        background=background,
    )


@router.post("/groups/{conversation_id}/leave")
def sair_do_grupo(
    conversation_id: int,
    background: BackgroundTasks,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    return _remove_group_member(
        db,
        conversation_id=conversation_id,
        member_user_id=user["id"],
        actor=user,
        background=background,
    )


@router.post("/conversations/{conversation_id}/read")
def marcar_como_lida(
    conversation_id: int,
    background: BackgroundTasks,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    tenant = _tenant(user)
    participant = db.scalar(
        select(ChatParticipant)
        .join(ChatConversation, ChatConversation.id == ChatParticipant.conversation_id)
        .where(
            ChatConversation.id == conversation_id,
            ChatConversation.tenant_key == tenant,
            ChatParticipant.user_id == user["id"],
        )
    )
    if not participant:
        raise HTTPException(404, "Conversa não encontrada.")
    agora = utcnow()
    participant.last_read_at = agora
    other_ids = list(
        db.scalars(
            select(ChatParticipant.user_id).where(
                ChatParticipant.conversation_id == conversation_id,
                ChatParticipant.user_id != user["id"],
            )
        )
    )
    db.commit()
    iso_read = agora.replace(tzinfo=dt.timezone.utc).isoformat()
    if other_ids:
        background.add_task(
            manager.send_to_users,
            other_ids,
            {
                "tipo": "dm_read",
                "type": "dm_read",
                "conversation_id": conversation_id,
                "user_id": user["id"],
                "last_read_at": iso_read,
            },
        )
    return {"ok": True, "last_read_at": iso_read}


@router.post(
    "/conversations/{conversation_id}/convert-protocol",
    status_code=201,
    response_model=ProtocoloOut,
)
def converter_em_protocolo(
    conversation_id: int,
    body: ChatConvertProtocolIn,
    background: BackgroundTasks,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    if not ({"protocolos.create", "protocol:own", "protocol:queue"} & set(user.get("permissoes") or [])):
        raise HTTPException(403, "Você não possui permissão para abrir protocolos.")

    tenant = _tenant(user)
    conv = db.scalar(
        select(ChatConversation)
        .join(ChatParticipant, ChatParticipant.conversation_id == ChatConversation.id)
        .where(
            ChatConversation.id == conversation_id,
            ChatConversation.tenant_key == tenant,
            ChatParticipant.user_id == user["id"],
        )
    )
    if not conv:
        raise HTTPException(404, "Conversa não encontrada.")

    if is_admin_or_master(user):
        origem = body.departamento_origem_chave or user.get("departamento_chave")
        if not origem:
            raise HTTPException(400, "Selecione o departamento de origem.")
    else:
        origem = user.get("departamento_chave")
        if not origem:
            raise HTTPException(403, "Seu usuário precisa pertencer a um departamento.")
        if body.departamento_origem_chave and body.departamento_origem_chave != origem:
            raise HTTPException(403, "A origem deve ser o departamento do seu usuário.")

    proximo = body.departamento_proximo_chave or None
    solicitados = [origem, body.departamento_chave] + ([proximo] if proximo else [])
    if len(set(solicitados)) != len(solicitados):
        raise HTTPException(400, "Origem, destino e próximo setor devem ser diferentes.")

    deptos = list(db.scalars(
        select(Department).where(Department.chave.in_(solicitados), Department.ativo.is_(True))
    ))
    deptos_by_key = {d.chave: d for d in deptos}
    if len(deptos_by_key) != len(solicitados):
        raise HTTPException(400, "Departamento de origem ou destino inválido/inativo.")
    depto_destino = deptos_by_key[body.departamento_chave]

    selected_messages: list[DirectMessage] = []
    if body.message_ids:
        selected_messages = list(db.scalars(
            select(DirectMessage).where(
                DirectMessage.conversation_id == conv.id,
                DirectMessage.id.in_(body.message_ids),
            )
        ))

    agora = utcnow()
    p = Protocol(
        numero=None,
        tenant_key=tenant,
        departamento_origem_chave=origem,
        departamento_chave=body.departamento_chave,
        departamento_proximo_chave=proximo,
        criado_por_user_id=user["id"],
        criado_por_nome=user["nome"],
        descricao=body.descricao.strip(),
        status="Aberto",
        workflow_state="ABERTO",
        critico=body.critico,
        criado_em=agora,
        atualizado_em=agora,
        sla_horas=depto_destino.sla_horas,
        sla_due_at=compute_department_sla_due_at(
            db,
            start_utc=agora,
            department=depto_destino,
            tenant_key=tenant,
        ),
    )
    db.add(p)
    db.flush()
    p.numero = f"{dt.datetime.now(_TZ):%Y%m%d}-{p.id:04d}"

    record_history(
        db,
        p,
        event="created",
        actor_id=user["id"],
        actor_nome=user["nome"],
        actor_role=user["papel"],
        trigger_type="user",
        trigger_source=f"chat:conv#{conv.id}",
        to_state="ABERTO",
        details={
            "status": "Aberto",
            "workflow_state": "ABERTO",
            "origem": origem,
            "destino": body.departamento_chave,
            "proximo": proximo,
            "origem_chat_conversation_id": conv.id,
        },
        created_at=agora,
    )

    for m in selected_messages:
        m.converted_protocol_numero = p.numero

    notify_department(
        db,
        departamento_chave=p.departamento_chave,
        tenant_key=tenant,
        tipo="chegou_setor",
        titulo=f"Chegou no seu setor · {p.numero}",
        mensagem=(
            f"Nova solicitação {p.numero} (convertida do Chat por {user['nome']}): "
            f"{deptos_by_key[origem].nome} → {depto_destino.nome}"
        ),
        severidade="warning" if p.critico else "info",
        protocolo_numero=p.numero,
        exclude_user_id=user["id"],
        created_at=agora,
    )

    participants = list(db.scalars(
        select(ChatParticipant.user_id).where(ChatParticipant.conversation_id == conv.id)
    ))
    db.commit()

    background.add_task(manager.broadcast, {
        "tipo": "novo_protocolo",
        "mensagem": (
            f"Nova solicitação {p.numero} (convertida do Chat): "
            f"{deptos_by_key[origem].nome} → {depto_destino.nome}"
        ),
        "protocolo": p.numero,
        "departamento": p.departamento_chave,
        "departamentos": list(protocol_departments(p)),
        "criado_por_user_id": p.criado_por_user_id,
        "tenant_key": tenant,
        "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
    })
    background.add_task(
        manager.send_to_users,
        participants,
        {
            "tipo": "dm_converted",
            "type": "dm_converted",
            "conversation_id": conv.id,
            "message_ids": [m.id for m in selected_messages],
            "protocolo_numero": p.numero,
        },
    )
    return p
