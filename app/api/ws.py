"""Endpoint WebSocket (/ws) para eventos em tempo real, chat interno e contexto curto."""
from collections import deque
import json
import time

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from ..core.config import settings
from ..core.rbac import is_admin_or_master
from ..core.security import consume_ws_ticket, resolve_user
from ..db import database
from ..db.database import get_db
from ..db.models import User
from ..services.chat_service import (
    get_conversation_participant_ids,
    persist_direct_message,
    serialize_message_for_ws,
)
from ..services.memory import MemoryService, short_term_memory, validate_scope_access
from ..services.realtime_service import manager

router = APIRouter()


@router.websocket("/ws")
async def ws_endpoint(ws: WebSocket, ticket: str = "", db=Depends(get_db)):
    ticket_data = consume_ws_ticket(ticket, db) if ticket else None
    user = (
        db.scalar(select(User).where(User.email == ticket_data["email"], User.ativo.is_(True)))
        if ticket_data
        else None
    )
    if not user:
        db.close()
        await ws.close(code=4401)  # não autenticado
        return
    resolved_user = resolve_user(user, db)
    db.close()
    if "protocolos.read" not in resolved_user.get("permissoes", []):
        await ws.close(code=4403)
        return
    tenant_key = resolved_user.get("tenant_key") or "default"
    became_online = await manager.connect(
        ws,
        is_admin=is_admin_or_master(resolved_user),
        departamento_chave=resolved_user.get("departamento_chave"),
        user_id=resolved_user["id"],
        tenant_key=tenant_key,
    )
    if became_online:
        await manager.broadcast_presence(
            user_id=resolved_user["id"],
            is_online=True,
            tenant_key=tenant_key,
        )
    msg_timestamps: deque[float] = deque()
    try:
        while True:
            raw_msg = await ws.receive_text()  # suporta "ping", "dm_send", "chat" e "contexto_curto"
            if len(raw_msg.encode("utf-8")) > settings.WS_MAX_MESSAGE_BYTES:
                await ws.send_json({"tipo": "erro", "mensagem": "Mensagem WebSocket excede o limite permitido."})
                continue
            now_mono = time.monotonic()
            while msg_timestamps and now_mono - msg_timestamps[0] > 60.0:
                msg_timestamps.popleft()
            if len(msg_timestamps) >= settings.WS_MAX_MESSAGES_PER_MINUTE:
                await ws.send_json({"tipo": "erro", "mensagem": "Limite de mensagens por minuto excedido."})
                continue
            msg_timestamps.append(now_mono)
            if raw_msg.startswith("{"):
                try:
                    data = json.loads(raw_msg)
                except json.JSONDecodeError:
                    continue
                msg_type = data.get("type") or data.get("tipo")
                if msg_type == "dm_send":
                    if "chat:internal_access" not in set(resolved_user.get("permissoes") or []):
                        await ws.send_json({"tipo": "erro", "mensagem": "Você não possui acesso ao chat interno."})
                        continue
                    try:
                        conv_id = int(data.get("conversation_id"))
                    except (TypeError, ValueError):
                        await ws.send_json({"tipo": "erro", "mensagem": "conversation_id inválido."})
                        continue
                    raw_reply_id = data.get("reply_to_message_id")
                    reply_to_id = None
                    if raw_reply_id is not None:
                        try:
                            reply_to_id = int(raw_reply_id)
                        except (TypeError, ValueError):
                            await ws.send_json({"tipo": "erro", "mensagem": "reply_to_message_id inválido."})
                            continue
                    with database.SessionLocal() as ws_db:
                        try:
                            saved_msg, saved_attachments, participant_ids = persist_direct_message(
                                ws_db,
                                sender_user=resolved_user,
                                conversation_id=conv_id,
                                content=str(data.get("content") or ""),
                                reply_to_message_id=reply_to_id,
                            )
                            serialized_msg = serialize_message_for_ws(
                                ws_db, saved_msg, saved_attachments
                            ).model_dump(mode="json")
                        except HTTPException as exc:
                            await ws.send_json({"tipo": "erro", "mensagem": exc.detail})
                            continue
                    payload = {
                        "tipo": "dm_message",
                        "type": "dm_message",
                        "conversation_id": conv_id,
                        "message": serialized_msg,
                    }
                    await manager.send_to_users(participant_ids, payload)
                elif msg_type == "dm_typing":
                    if "chat:internal_access" not in set(resolved_user.get("permissoes") or []):
                        continue
                    try:
                        conv_id = int(data.get("conversation_id"))
                    except (TypeError, ValueError):
                        continue
                    with database.SessionLocal() as ws_db:
                        participant_ids = get_conversation_participant_ids(
                            ws_db,
                            conversation_id=conv_id,
                            user_id=resolved_user["id"],
                            tenant_key=tenant_key,
                        )
                    targets = [uid for uid in participant_ids if uid != resolved_user["id"]]
                    if targets:
                        await manager.send_to_users(
                            targets,
                            {
                                "tipo": "dm_typing",
                                "type": "dm_typing",
                                "conversation_id": conv_id,
                                "user_id": resolved_user["id"],
                                "user_name": resolved_user["nome"],
                                "is_typing": bool(data.get("is_typing")),
                            },
                        )
                elif msg_type == "chat" and data.get("mensagem"):
                    scope_type = data.get("scope_type") or "usuario"
                    scope_id = data.get("scope_id")
                    with database.SessionLocal() as ws_db:
                        try:
                            sanitized_resp, _ = MemoryService.run_chat_turn(
                                ws_db,
                                resolved_user,
                                mensagem=str(data["mensagem"])[:4000],
                                scope_type=scope_type,
                                scope_id=scope_id,
                                canal="websocket",
                            )
                        except HTTPException as exc:
                            await ws.send_json({"tipo": "erro", "mensagem": exc.detail})
                            continue
                    await ws.send_json(sanitized_resp)
                elif msg_type == "contexto_curto" and data.get("conteudo"):
                    scope_type = data.get("scope_type") or "usuario"
                    scope_id = data.get("scope_id")
                    with database.SessionLocal() as ws_db:
                        try:
                            normalized_id, _, _ = validate_scope_access(
                                ws_db, resolved_user, scope_type, scope_id
                            )
                        except HTTPException as exc:
                            await ws.send_json({"tipo": "erro", "mensagem": exc.detail})
                            continue
                    item = short_term_memory.append(
                        tenant_key=tenant_key,
                        user_id=resolved_user["id"],
                        scope_type=scope_type,
                        scope_id=normalized_id,
                        role=data.get("role") if data.get("role") in {"user", "assistant", "system"} else "user",
                        conteudo=str(data["conteudo"])[:4000],
                        canal="websocket",
                    )
                    await ws.send_json({
                        "tipo": "contexto_curto_salvo",
                        "id": item["id"],
                        "scope_type": item["scope_type"],
                        "scope_id": item["scope_id"],
                    })
    except WebSocketDisconnect:
        pass
    finally:
        uid, disc_tenant, became_offline = manager.disconnect(ws)
        if became_offline and uid is not None:
            await manager.broadcast_presence(
                user_id=uid,
                is_online=False,
                tenant_key=disc_tenant or tenant_key,
            )
