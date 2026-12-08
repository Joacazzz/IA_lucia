"""Endpoints de Memória Contextual (curto vs. longo prazo), busca semântica e snapshots."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select

from ...core.config import settings
from ...core.rbac import is_admin_or_master
from ...core.security import require_any_permission, require_permission
from ...db.database import get_db
from ...db.models import LongTermMemory, SessionSnapshot
from ...schemas import (
    ChatPipelineIn,
    ConsolidarMemoriaIn,
    ContextoRecuperadoOut,
    LongTermMemoryIn,
    LongTermMemoryOut,
    MemoryAuditOut,
    MemoryCategory,
    MemoryScopeType,
    MemorySearchHitOut,
    MemorySearchIn,
    SessionSnapshotOut,
    ShortTermMemoryIn,
    ShortTermMemoryOut,
    SnapshotCreateIn,
)
from ...services.memory import (
    MemoryService,
    create_long_term_memory,
    generate_scoped_snapshot,
    memory_scope_conditions,
    search_long_term_memories,
    short_term_memory,
    snapshot_scope_conditions,
    validate_scope_access,
)

router = APIRouter(prefix="/memoria", tags=["Memória Contextual"])
admin_router = APIRouter(prefix="/admin", tags=["Administração e Auditoria"])


def _tenant(user: dict) -> str:
    return user.get("tenant_key") or "default"


@router.get("/curto-prazo", response_model=list[ShortTermMemoryOut])
def listar_curto_prazo(
    scope_type: MemoryScopeType = "usuario",
    scope_id: Optional[str] = None,
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("memoria.read", "memory:individual", "memory:global_manage")),
):
    normalized_id, _, _ = validate_scope_access(db, user, scope_type, scope_id)
    return short_term_memory.list_items(
        tenant_key=_tenant(user),
        user_id=user["id"],
        scope_type=scope_type,
        scope_id=normalized_id,
    )


@router.post("/curto-prazo", status_code=201, response_model=ShortTermMemoryOut)
def registrar_curto_prazo(
    body: ShortTermMemoryIn,
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("memoria.write", "memory:individual", "memory:global_manage")),
):
    normalized_id, _, _ = validate_scope_access(db, user, body.scope_type, body.scope_id)
    return short_term_memory.append(
        tenant_key=_tenant(user),
        user_id=user["id"],
        scope_type=body.scope_type,
        scope_id=normalized_id,
        role=body.role,
        conteudo=body.conteudo,
        canal=body.canal,
        metadata=body.metadata,
    )


@router.delete("/curto-prazo")
def limpar_curto_prazo(
    scope_type: MemoryScopeType = "usuario",
    scope_id: Optional[str] = None,
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("memoria.write", "memory:individual", "memory:global_manage")),
):
    normalized_id, _, _ = validate_scope_access(db, user, scope_type, scope_id)
    removidos = short_term_memory.clear(
        tenant_key=_tenant(user),
        user_id=user["id"],
        scope_type=scope_type,
        scope_id=normalized_id,
    )
    return {"removidos": removidos}


@router.get("/longo-prazo", response_model=list[LongTermMemoryOut])
def listar_longo_prazo(
    scope_type: Optional[MemoryScopeType] = None,
    scope_id: Optional[str] = None,
    categoria: Optional[MemoryCategory] = None,
    limit: int = Query(50, ge=1, le=200),
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("memoria.read", "memory:individual", "memory:global_manage")),
):
    conditions = memory_scope_conditions(user)
    if scope_type:
        if scope_id:
            normalized_id, _, _ = validate_scope_access(db, user, scope_type, scope_id)
            conditions.append(LongTermMemory.scope_id == normalized_id)
        conditions.append(LongTermMemory.scope_type == scope_type)
    if categoria:
        conditions.append(LongTermMemory.categoria == categoria)
    return list(db.scalars(
        select(LongTermMemory)
        .where(*conditions)
        .order_by(LongTermMemory.atualizado_em.desc(), LongTermMemory.id.desc())
        .limit(limit)
    ))


@router.post("/longo-prazo", status_code=201, response_model=LongTermMemoryOut)
def criar_longo_prazo(
    body: LongTermMemoryIn,
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("memoria.write", "memory:individual", "memory:global_manage")),
):
    item = create_long_term_memory(
        db,
        user=user,
        scope_type=body.scope_type,
        scope_id=body.scope_id,
        categoria=body.categoria,
        titulo=body.titulo,
        conteudo=body.conteudo,
        aprovar=body.aprovar,
        metadata=body.metadata,
    )
    db.commit()
    return item


@router.post("/global/{memory_id}/aprovar", response_model=LongTermMemoryOut)
def aprovar_memoria_global(
    memory_id: int,
    db=Depends(get_db),
    user: dict = Depends(require_permission("memory:global_manage")),
):
    return MemoryService.approve_global_memory(db, user, memory_id)


@router.post("/chat")
def chat_com_memoria_silenciosa(
    body: ChatPipelineIn,
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("memory:individual", "memoria.read")),
):
    response_payload, _ = MemoryService.run_chat_turn(
        db,
        user,
        mensagem=body.mensagem,
        scope_type=body.scope_type,
        scope_id=body.scope_id,
        canal="http",
    )
    return response_payload


@router.delete("/longo-prazo/{memory_id}")
def remover_longo_prazo(
    memory_id: int,
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("memoria.write", "memory:individual", "memory:global_manage")),
):
    item = db.scalar(
        select(LongTermMemory).where(
            LongTermMemory.id == memory_id,
            *memory_scope_conditions(user),
        )
    )
    if not item:
        raise HTTPException(404, "Memória não encontrada no escopo do seu acesso.")
    if item.owner_user_id != user["id"] and not (
        is_admin_or_master(user) and item.scope_type != "usuario"
    ):
        raise HTTPException(403, "Você só pode remover memórias criadas por você.")
    item.ativo = False
    db.commit()
    return {"mensagem": "Memória arquivada."}


@router.post("/buscar", response_model=list[MemorySearchHitOut])
def buscar_memorias(
    body: MemorySearchIn,
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("memoria.read", "memory:individual", "memory:global_manage")),
):
    hits = search_long_term_memories(
        db,
        user=user,
        query=body.query,
        scope_type=body.scope_type,
        scope_id=body.scope_id,
        categoria=body.categoria,
        limit=body.limit,
        min_score=body.min_score,
    )
    return [
        MemorySearchHitOut(
            similaridade=score,
            memoria=LongTermMemoryOut.model_validate(item),
        )
        for item, score in hits
    ]


@router.post("/consolidar", status_code=201, response_model=LongTermMemoryOut)
def consolidar_curto_em_longo(
    body: ConsolidarMemoriaIn,
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("memoria.write", "memory:individual", "memory:global_manage")),
):
    normalized_id, _, _ = validate_scope_access(db, user, body.scope_type, body.scope_id)
    turns = short_term_memory.list_items(
        tenant_key=_tenant(user),
        user_id=user["id"],
        scope_type=body.scope_type,
        scope_id=normalized_id,
    )
    if not turns:
        raise HTTPException(400, "Não há itens efêmeros na memória de curto prazo para consolidar.")

    conteudo = "\n".join(f"[{t['role']}] {t['conteudo']}" for t in turns)
    item = create_long_term_memory(
        db,
        user=user,
        scope_type=body.scope_type,
        scope_id=normalized_id,
        categoria=body.categoria,
        titulo=body.titulo,
        conteudo=conteudo,
        metadata={"origem": "consolidacao_curto_prazo", "total_turnos": len(turns)},
    )
    db.commit()
    if body.limpar_curto_prazo:
        short_term_memory.clear(
            tenant_key=_tenant(user),
            user_id=user["id"],
            scope_type=body.scope_type,
            scope_id=normalized_id,
        )
    return item


@router.get("/snapshots", response_model=list[SessionSnapshotOut])
def listar_snapshots(
    scope_type: Optional[MemoryScopeType] = None,
    scope_id: Optional[str] = None,
    protocolo_numero: Optional[str] = None,
    limit: int = Query(30, ge=1, le=100),
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("memoria.read", "memory:individual", "memory:global_manage")),
):
    conditions = snapshot_scope_conditions(user)
    if protocolo_numero:
        normalized_id, _, _ = validate_scope_access(db, user, "protocolo", protocolo_numero)
        conditions.append(SessionSnapshot.protocolo_numero == normalized_id)
    elif scope_type:
        if scope_id:
            normalized_id, _, _ = validate_scope_access(db, user, scope_type, scope_id)
            conditions.append(SessionSnapshot.scope_id == normalized_id)
        conditions.append(SessionSnapshot.scope_type == scope_type)

    return list(db.scalars(
        select(SessionSnapshot)
        .where(*conditions)
        .order_by(SessionSnapshot.criado_em.desc(), SessionSnapshot.id.desc())
        .limit(limit)
    ))


@router.post("/snapshots", status_code=201, response_model=SessionSnapshotOut)
def criar_snapshot(
    body: SnapshotCreateIn,
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("memoria.write", "memory:individual", "memory:global_manage")),
):
    snapshot = generate_scoped_snapshot(
        db,
        user=user,
        scope_type=body.scope_type,
        scope_id=body.scope_id,
        gatilho=body.gatilho,
        limpar_curto_prazo=body.limpar_curto_prazo,
    )
    db.commit()
    return snapshot


@router.get("/contexto", response_model=ContextoRecuperadoOut)
def recuperar_contexto(
    scope_type: MemoryScopeType = "usuario",
    scope_id: Optional[str] = None,
    q: Optional[str] = Query(default=None, max_length=500),
    limit: int = Query(default=8, ge=1, le=30),
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("memoria.read", "memory:individual", "memory:global_manage")),
):
    normalized_id, _, _ = validate_scope_access(db, user, scope_type, scope_id)
    tenant = _tenant(user)

    ultimo_snapshot = db.scalar(
        select(SessionSnapshot)
        .where(
            *snapshot_scope_conditions(user),
            SessionSnapshot.scope_type == scope_type,
            SessionSnapshot.scope_id == normalized_id,
        )
        .order_by(SessionSnapshot.criado_em.desc(), SessionSnapshot.id.desc())
        .limit(1)
    )

    curto = short_term_memory.list_items(
        tenant_key=tenant,
        user_id=user["id"],
        scope_type=scope_type,
        scope_id=normalized_id,
    )

    if q and q.strip():
        hits = search_long_term_memories(
            db,
            user=user,
            query=q.strip(),
            scope_type=scope_type,
            scope_id=normalized_id,
            limit=limit,
            min_score=0.01,
        )
    else:
        recent = list(db.scalars(
            select(LongTermMemory)
            .where(
                *memory_scope_conditions(user),
                LongTermMemory.scope_type == scope_type,
                LongTermMemory.scope_id == normalized_id,
            )
            .order_by(LongTermMemory.atualizado_em.desc(), LongTermMemory.id.desc())
            .limit(limit)
        ))
        hits = [(item, 1.0) for item in recent]

    return ContextoRecuperadoOut(
        tenant_key=tenant,
        scope_type=scope_type,
        scope_id=normalized_id,
        ultimo_snapshot=(
            SessionSnapshotOut.model_validate(ultimo_snapshot) if ultimo_snapshot else None
        ),
        curto_prazo=curto,
        longo_prazo=[
            MemorySearchHitOut(
                similaridade=score,
                memoria=LongTermMemoryOut.model_validate(item),
            )
            for item, score in hits
        ],
    )


@admin_router.get("/memories/audit", response_model=MemoryAuditOut)
def auditar_memorias_master(
    limit: int = Query(100, ge=1, le=500),
    db=Depends(get_db),
    user: dict = Depends(require_permission("memory:audit")),
):
    return MemoryService.audit_memories(db, user, limit=limit)


@admin_router.get("/system/config")
def configuracao_sistema_master(
    _user: dict = Depends(require_permission("system:config")),
):
    return {
        "timezone": settings.TIMEZONE,
        "token_horas": settings.TOKEN_HORAS,
        "sla_worker_enabled": settings.SLA_WORKER_ENABLED,
        "sla_check_interval_seconds": settings.SLA_CHECK_INTERVAL_SECONDS,
        "sla_warning_minutes": settings.SLA_WARNING_MINUTES,
        "stalled_protocol_hours": settings.STALLED_PROTOCOL_HOURS,
        "webhook_configured": bool(settings.ALERT_WEBHOOK_URL),
        "require_approval_for_config_changes": settings.REQUIRE_APPROVAL_FOR_CONFIG_CHANGES,
        "memory_short_term_ttl_seconds": settings.MEMORY_SHORT_TERM_TTL_SECONDS,
        "memory_short_term_max_items": settings.MEMORY_SHORT_TERM_MAX_ITEMS,
        "memory_embedding_dims": settings.MEMORY_EMBEDDING_DIMS,
    }
