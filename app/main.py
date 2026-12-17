import asyncio
from contextlib import asynccontextmanager
import logging

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .api import ws
from .api.routers import (
    aprovacoes,
    auth,
    chat,
    dashboard,
    departamentos,
    memoria,
    notificacoes,
    protocolos,
    roles,
    usuarios,
)
from .core.config import settings
from .core.middleware import MaxBodySizeMiddleware, SecurityHeadersMiddleware
from .db.database import get_db
from .db.seed import init_db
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


app = FastAPI(
    title="API Sistema Lucía",
    version="2.1.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.ENABLE_API_DOCS else None,
    redoc_url="/redoc" if settings.ENABLE_API_DOCS else None,
    openapi_url="/openapi.json" if settings.ENABLE_API_DOCS else None,
)

app.add_middleware(GZipMiddleware, minimum_size=1024)  # listas JSON comprimem ~80%
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key"],
    expose_headers=["X-Total-Count"],
)
app.add_middleware(SecurityHeadersMiddleware, hsts=settings.ENABLE_HSTS)
app.add_middleware(MaxBodySizeMiddleware, max_bytes=settings.MAX_REQUEST_BODY_BYTES)

for r in (auth, departamentos, protocolos, usuarios, dashboard, roles, notificacoes, aprovacoes, memoria, chat):
    app.include_router(r.router)
app.include_router(aprovacoes.workflows_router)
app.include_router(memoria.admin_router)
app.include_router(ws.router)


@app.get("/", tags=["Sistema"])
def raiz():
    return {"sistema": "Lucía", "status": "online", "docs": "/docs"}


@app.get("/health", tags=["Sistema"])
def health(db=Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(503, "Banco de dados indisponível.") from exc
    return {"status": "ok", "database": "ok"}
