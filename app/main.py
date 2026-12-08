import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from sqlalchemy import select

from .api.routers import (
    aprovacoes,
    auth,
    dashboard,
    departamentos,
    notificacoes,
    protocolos,
    roles,
    usuarios,
)
from .core.config import settings
from .core.security import consume_ws_ticket, resolve_user
from .db.database import get_db
from .db.models import User
from .db.seed import init_db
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

for r in (auth, departamentos, protocolos, usuarios, dashboard, roles, notificacoes, aprovacoes):
    app.include_router(r.router)
app.include_router(aprovacoes.workflows_router)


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
        is_admin=resolved_user.get("papel") == "admin",
        departamento_chave=resolved_user.get("departamento_chave"),
        user_id=resolved_user["id"],
    )
    try:
        while True:
            await ws.receive_text()  # mantém a conexão; o cliente envia "ping" periódico
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(ws)
