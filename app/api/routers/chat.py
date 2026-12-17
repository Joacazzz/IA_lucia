"""Chat interno de mensagens diretas (1:1), grupos rápidos, anexos e conversão em protocolo."""
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Query

from ...core.security import require_permission
from ...db.database import get_db
from ...schemas import (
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
    DirectMessageOut,
    ProtocoloOut,
)
from ...services import chat_service
from ...services.attachments_service import INLINE_PREVIEW_TYPES, build_attachment_response
from ...services.realtime_service import manager
from ...services.webhooks import dispatch_configured_webhook

router = APIRouter(prefix="/chat", tags=["Chat Interno"])


@router.get("/contacts", response_model=list[ChatContactOut])
def buscar_contatos(
    q: Optional[str] = Query(default=None, max_length=100),
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    return chat_service.search_contacts(db, user, q=q)


@router.post("/direct/{target_user_id}", response_model=ChatConversationOut)
def abrir_ou_criar_dm(
    target_user_id: int,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    return chat_service.open_or_create_dm(db, user, target_user_id)


@router.post("/groups", status_code=201, response_model=ChatConversationOut)
def criar_grupo_rapido(
    body: ChatGroupCreateIn,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    return chat_service.create_group(db, user, body)


@router.get("/conversations", response_model=list[ChatConversationOut])
def listar_conversas(
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    return chat_service.list_conversations(db, user)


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
    return chat_service.list_messages(
        db,
        user,
        conversation_id,
        limit=limit,
        before=before,
        q=q,
        somente_anexos=somente_anexos,
    )


@router.get("/conversations/{conversation_id}/attachments/{attachment_id}")
def baixar_anexo_chat(
    conversation_id: int,
    attachment_id: int,
    download: bool = False,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    anexo = chat_service.get_chat_attachment(db, user, conversation_id, attachment_id)
    return build_attachment_response(
        anexo.conteudo,
        content_type=anexo.content_type,
        nome_arquivo=anexo.nome_arquivo,
        download=download,
        inline_types=INLINE_PREVIEW_TYPES,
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
    msg_out, participant_ids = chat_service.send_message_rest(db, user, conversation_id, body)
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
    msg_out, participant_ids = chat_service.edit_message(
        db, user, conversation_id, message_id, body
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
    msg_out, participant_ids = chat_service.delete_message(db, user, conversation_id, message_id)
    background.add_task(
        manager.send_to_users,
        participant_ids,
        {
            "tipo": "dm_deleted",
            "type": "dm_deleted",
            "conversation_id": conversation_id,
            "message_id": msg_out.id,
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
    summaries, raw_reactions, participant_ids = chat_service.toggle_reaction(
        db, user, conversation_id, message_id, body
    )
    background.add_task(
        manager.send_to_users,
        participant_ids,
        {
            "tipo": "dm_reaction",
            "type": "dm_reaction",
            "conversation_id": conversation_id,
            "message_id": message_id,
            "reactions": raw_reactions,
        },
    )
    return summaries


@router.patch("/groups/{conversation_id}", response_model=ChatConversationOut)
def renomear_grupo(
    conversation_id: int,
    body: ChatGroupUpdateIn,
    background: BackgroundTasks,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    conv_out, participant_ids = chat_service.rename_group(db, user, conversation_id, body)
    background.add_task(
        manager.send_to_users,
        participant_ids,
        {
            "tipo": "chat_group_updated",
            "type": "chat_group_updated",
            "conversation_id": conv_out.id,
            "action": "renamed",
            "name": conv_out.name,
        },
    )
    return conv_out


@router.post("/groups/{conversation_id}/members", response_model=ChatConversationOut)
def adicionar_membros_grupo(
    conversation_id: int,
    body: ChatGroupMembersIn,
    background: BackgroundTasks,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    conv_out, participant_ids = chat_service.add_group_members(db, user, conversation_id, body)
    background.add_task(
        manager.send_to_users,
        participant_ids,
        {
            "tipo": "chat_group_updated",
            "type": "chat_group_updated",
            "conversation_id": conv_out.id,
            "action": "members_added",
        },
    )
    return conv_out


@router.delete("/groups/{conversation_id}/members/{member_user_id}")
def remover_membro_grupo(
    conversation_id: int,
    member_user_id: int,
    background: BackgroundTasks,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    result, notify_ids = chat_service.remove_group_member(
        db,
        conversation_id=conversation_id,
        member_user_id=member_user_id,
        actor=user,
    )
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
    return result


@router.post("/groups/{conversation_id}/leave")
def sair_do_grupo(
    conversation_id: int,
    background: BackgroundTasks,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    result, notify_ids = chat_service.remove_group_member(
        db,
        conversation_id=conversation_id,
        member_user_id=user["id"],
        actor=user,
    )
    background.add_task(
        manager.send_to_users,
        notify_ids,
        {
            "tipo": "chat_group_updated",
            "type": "chat_group_updated",
            "conversation_id": conversation_id,
            "action": "member_removed",
            "removed_user_id": user["id"],
        },
    )
    return result


@router.post("/conversations/{conversation_id}/read")
def marcar_como_lida(
    conversation_id: int,
    background: BackgroundTasks,
    db=Depends(get_db),
    user: dict = Depends(require_permission("chat:internal_access")),
):
    iso_read, other_ids = chat_service.mark_conversation_read(db, user, conversation_id)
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
    protocol, broadcast_event, dm_converted_event, participants, alert_payload = (
        chat_service.convert_conversation_to_protocol(db, user, conversation_id, body)
    )
    background.add_task(manager.broadcast, broadcast_event)
    if alert_payload is not None:
        background.add_task(dispatch_configured_webhook, alert_payload)
    background.add_task(manager.send_to_users, participants, dm_converted_event)
    return protocol
