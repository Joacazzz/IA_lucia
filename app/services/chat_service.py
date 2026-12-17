"""Serviço de domínio do chat interno (1:1, grupos, anexos, reações e conversão em protocolo)."""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer

from ..core.config import settings
from ..core.rbac import is_admin_or_master
from ..core.time import utcnow
from ..db.models import (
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
from ..schemas import (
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
)
from .access_service import protocol_departments
from .attachments_service import decode_chat_attachment
from .notification_service import notify_department
from .realtime_service import manager
from .sla_service import compute_department_sla_due_at
from .webhooks import build_protocol_alert_payload
from .workflow_service import record_history

_TZ = ZoneInfo(settings.TIMEZONE)
_BUSY_PRESENCE = frozenset({"em_reuniao", "ausente", "volto_ja", "horario_almoco"})


def _tenant(user: dict) -> str:
    return user.get("tenant_key") or "default"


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


def _require_participant(db, conversation_id: int, user: dict) -> ChatParticipant:
    participant = db.scalar(
        select(ChatParticipant)
        .join(ChatConversation, ChatConversation.id == ChatParticipant.conversation_id)
        .where(
            ChatConversation.id == conversation_id,
            ChatConversation.tenant_key == _tenant(user),
            ChatParticipant.user_id == user["id"],
        )
    )
    if not participant:
        raise HTTPException(404, "Conversa não encontrada.")
    return participant


def _require_group_conversation(db, conversation_id: int, user: dict) -> ChatConversation:
    conv = db.scalar(
        select(ChatConversation)
        .join(ChatParticipant, ChatParticipant.conversation_id == ChatConversation.id)
        .where(
            ChatConversation.id == conversation_id,
            ChatConversation.tenant_key == _tenant(user),
            ChatConversation.type == "GROUP",
            ChatParticipant.user_id == user["id"],
        )
    )
    if not conv:
        raise HTTPException(404, "Grupo não encontrado.")
    return conv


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


def search_contacts(db, user: dict, *, q: str | None = None) -> list[ChatContactOut]:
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
    rank = {"ONLINE": 0, "OCUPADO": 1, "OFFLINE": 2}
    contacts.sort(key=lambda c: (rank.get(c.online_status, 9), c.name.casefold()))
    return contacts


def open_or_create_dm(db, user: dict, target_user_id: int) -> ChatConversationOut:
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


def create_group(db, user: dict, body: ChatGroupCreateIn) -> ChatConversationOut:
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


def list_conversations(db, user: dict) -> list[ChatConversationOut]:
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


def list_messages(
    db,
    user: dict,
    conversation_id: int,
    *,
    limit: int = 50,
    before: int | None = None,
    q: str | None = None,
    somente_anexos: bool = False,
) -> ChatMessagePageOut:
    _require_participant(db, conversation_id, user)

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


def get_chat_attachment(
    db,
    user: dict,
    conversation_id: int,
    attachment_id: int,
) -> DirectMessageAttachment:
    _require_participant(db, conversation_id, user)
    anexo = db.scalar(
        select(DirectMessageAttachment).where(
            DirectMessageAttachment.id == attachment_id,
            DirectMessageAttachment.conversation_id == conversation_id,
        )
    )
    if not anexo:
        raise HTTPException(404, "Anexo não encontrado.")
    return anexo


def send_message_rest(
    db,
    user: dict,
    conversation_id: int,
    body: ChatMessageIn,
) -> tuple[DirectMessageOut, list[int]]:
    decoded_attachments = [
        decode_chat_attachment(anexo)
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
    return serialize_message_for_ws(db, msg, saved_attachments), participant_ids


def edit_message(
    db,
    user: dict,
    conversation_id: int,
    message_id: int,
    body: ChatMessageEditIn,
) -> tuple[DirectMessageOut, list[int]]:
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
    return msg_out, participant_ids


def delete_message(
    db,
    user: dict,
    conversation_id: int,
    message_id: int,
) -> tuple[DirectMessageOut, list[int]]:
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

    return _serialize_message(msg, [], reply_to=None, reactions=[]), participant_ids


def toggle_reaction(
    db,
    user: dict,
    conversation_id: int,
    message_id: int,
    body: ChatReactionToggleIn,
) -> tuple[list[ChatReactionSummaryOut], list[dict], list[int]]:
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
    return _to_reaction_summaries(raw_reactions, user["id"]), raw_reactions, participant_ids


def rename_group(
    db,
    user: dict,
    conversation_id: int,
    body: ChatGroupUpdateIn,
) -> tuple[ChatConversationOut, list[int]]:
    conv = _require_group_conversation(db, conversation_id, user)
    conv.name = body.name
    db.commit()

    participant_ids = list(
        db.scalars(select(ChatParticipant.user_id).where(ChatParticipant.conversation_id == conv.id))
    )
    deptos_by_key = {d.chave: d for d in db.scalars(select(Department))}
    roles_by_key = {r.chave: r for r in db.scalars(select(Role))}
    conv_out = _hydrate_conversation(
        db, conv, user["id"], deptos_by_key=deptos_by_key, roles_by_key=roles_by_key
    )
    return conv_out, participant_ids


def add_group_members(
    db,
    user: dict,
    conversation_id: int,
    body: ChatGroupMembersIn,
) -> tuple[ChatConversationOut, list[int]]:
    conv = _require_group_conversation(db, conversation_id, user)
    tenant = _tenant(user)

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

    deptos_by_key = {d.chave: d for d in db.scalars(select(Department))}
    roles_by_key = {r.chave: r for r in db.scalars(select(Role))}
    conv_out = _hydrate_conversation(
        db, conv, user["id"], deptos_by_key=deptos_by_key, roles_by_key=roles_by_key
    )
    return conv_out, list(existing_ids)


def remove_group_member(
    db,
    *,
    conversation_id: int,
    member_user_id: int,
    actor: dict,
) -> tuple[dict, list[int]]:
    conv = _require_group_conversation(db, conversation_id, actor)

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

    return {"ok": True, "removed_user_id": member_user_id, "remaining_members": remaining_count}, notify_ids


def mark_conversation_read(
    db,
    user: dict,
    conversation_id: int,
) -> tuple[str, list[int]]:
    participant = _require_participant(db, conversation_id, user)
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
    return iso_read, other_ids


def convert_conversation_to_protocol(
    db,
    user: dict,
    conversation_id: int,
    body: ChatConvertProtocolIn,
) -> tuple[Protocol, dict, dict, list[int]]:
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

    broadcast_event = {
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
    }
    dm_converted_event = {
        "tipo": "dm_converted",
        "type": "dm_converted",
        "conversation_id": conv.id,
        "message_ids": [m.id for m in selected_messages],
        "protocolo_numero": p.numero,
    }
    alert_payload = None
    if p.critico:
        alert_payload = build_protocol_alert_payload(
            p,
            tipo="novo_protocolo_critico",
            severidade="critical",
            mensagem=(
                f"Protocolo crítico {p.numero} aberto (via Chat por {user['nome']}): "
                f"{deptos_by_key[origem].nome} → {depto_destino.nome}"
            ),
            origem_nome=deptos_by_key[origem].nome,
            destino_nome=depto_destino.nome,
            extra={"origem_chat_conversation_id": conv.id},
        )
    return p, broadcast_event, dm_converted_event, participants, alert_payload
