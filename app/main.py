import asyncio
import json
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from sqlalchemy import select

from .api.routers import (
    aprovacoes,
    auth,
    dashboard,
    departamentos,
    memoria,
    notificacoes,
    protocolos,
    roles,
    usuarios,
)
from .core.config import settings
from .core.rbac import is_admin_or_master
from .core.security import consume_ws_ticket, resolve_user
from .db import database
from .db.database import get_db
from .db.models import User
from .db.seed import init_db
from .services.memory import MemoryService, short_term_memory, validate_scope_access
from .services.realtime import manager
from .services.sla_worker import run_sla_worker_loop

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    stop_event = asyncio.Event()
    worker_task = None
    if settings.SLA_WORKER_ENABLED:
        worker_task = asyncio.create_task(run_sla_worker_loop(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        if worker_task is not None:
            worker_task.cancel()
            try:
                await worker_task
            except asyncio.CancelledError:
                pass


app = FastAPI(title="API Sistema Lucía", version="2.1.0", lifespan=lifespan)

app.add_middleware(GZipMiddleware, minimum_size=1024)  # listas JSON comprimem ~80%
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Total-Count"],
)

for r in (auth, departamentos, protocolos, usuarios, dashboard, roles, notificacoes, aprovacoes, memoria):
    app.include_router(r.router)
app.include_router(aprovacoes.workflows_router)
app.include_router(memoria.admin_router)


@app.get("/", tags=["Sistema"])
def raiz():
    return {"sistema": "Lucía", "status": "online", "docs": "/docs"}


@app.get("/health", tags=["Sistema"])
def health():
    return {"status": "ok"}


@app.websocket("/ws")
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
    await manager.connect(
        ws,
        is_admin=is_admin_or_master(resolved_user),
        departamento_chave=resolved_user.get("departamento_chave"),
        user_id=resolved_user["id"],
        tenant_key=resolved_user.get("tenant_key") or "default",
    )
    try:
        while True:
            raw_msg = await ws.receive_text()  # mantém a conexão; suporta "ping", "chat" e contexto efêmero
            if raw_msg.startswith("{"):
                try:
                    data = json.loads(raw_msg)
                except json.JSONDecodeError:
                    continue
                if data.get("tipo") == "chat" and data.get("mensagem"):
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
                elif data.get("tipo") == "contexto_curto" and data.get("conteudo"):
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
                        tenant_key=resolved_user.get("tenant_key") or "default",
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
        manager.disconnect(ws)
