"""Validação de escopos e operações de memória de longo prazo."""
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import and_, or_, select

from ...core.rbac import is_admin_or_master
from ...core.time import utcnow
from ...db.models import Department, LongTermMemory, Protocol, SessionSnapshot
from ..access_service import protocol_filter
from .embeddings import _TOKEN_RE, _normalize_text, compute_text_embedding, cosine_similarity


def _user_tenant(user: dict) -> str:
    return user.get("tenant_key") or "default"


def validate_scope_access(
    db,
    user: dict,
    scope_type: str,
    scope_id: Optional[str] = None,
) -> tuple[str, Optional[str], Optional[Protocol]]:
    """Valida rigorosamente se o JWT do usuário pode ler/gravar no escopo solicitado."""
    tenant = _user_tenant(user)

    if scope_type == "global":
        return "global", None, None

    if scope_type == "usuario":
        expected = str(user["id"])
        if scope_id and str(scope_id).strip() != expected:
            raise HTTPException(
                403,
                "Isolamento de contexto: você só pode acessar sua própria memória privada.",
            )
        return expected, user.get("departamento_chave"), None

    if scope_type == "departamento":
        dept_key = (scope_id or user.get("departamento_chave") or "").strip()
        if not dept_key:
            raise HTTPException(400, "Informe o departamento para o escopo de departamento.")
        if not is_admin_or_master(user) and user.get("departamento_chave") != dept_key:
            raise HTTPException(
                403,
                "Isolamento de contexto: você só pode acessar memórias do seu departamento.",
            )
        dept = db.scalar(
            select(Department).where(Department.chave == dept_key, Department.ativo.is_(True))
        )
        if not dept:
            raise HTTPException(404, "Departamento não encontrado.")
        return dept_key, dept_key, None

    if scope_type == "protocolo":
        numero = (scope_id or "").strip()
        if not numero:
            raise HTTPException(400, "Informe o número do protocolo para o escopo de protocolo.")
        protocol = db.scalar(
            select(Protocol).where(
                Protocol.numero == numero,
                Protocol.tenant_key == tenant,
                *protocol_filter(user),
            )
        )
        if not protocol:
            raise HTTPException(404, "Protocolo não encontrado no escopo do seu acesso.")
        return protocol.numero, protocol.departamento_chave, protocol

    raise HTTPException(400, f"Tipo de escopo inválido: {scope_type}.")


def _accessible_protocol_ids_subquery(user: dict):
    return select(Protocol.id).where(*protocol_filter(user))


def memory_scope_conditions(user: dict) -> list:
    """Predicados SQL obrigatórios de isolamento (tenant + usuário + departamento + protocolo + global)."""
    tenant = _user_tenant(user)
    is_elevated = is_admin_or_master(user)
    can_manage_global = "memory:global_manage" in set(user.get("permissoes") or [])
    user_id = user["id"]
    dept = user.get("departamento_chave")
    allowed_protocols = _accessible_protocol_ids_subquery(user)

    scope_branches = [
        # Escopo privado do usuário: NUNCA visível para outro usuário (nem admin).
        and_(
            LongTermMemory.scope_type == "usuario",
            LongTermMemory.owner_user_id == user_id,
        ),
        # Escopo de protocolo: respeita rigorosamente o acesso ao protocolo.
        and_(
            LongTermMemory.scope_type == "protocolo",
            LongTermMemory.protocol_id.in_(allowed_protocols),
        ),
    ]

    if can_manage_global and is_elevated:
        scope_branches.append(LongTermMemory.scope_type == "global")

    if is_elevated:
        scope_branches.append(LongTermMemory.scope_type == "departamento")
    elif dept:
        scope_branches.append(
            and_(
                LongTermMemory.scope_type == "departamento",
                LongTermMemory.departamento_chave == dept,
            )
        )

    return [
        LongTermMemory.tenant_key == tenant,
        LongTermMemory.ativo.is_(True),
        or_(*scope_branches),
    ]


def snapshot_scope_conditions(user: dict) -> list:
    """Predicados SQL obrigatórios de isolamento para snapshots de sessões."""
    tenant = _user_tenant(user)
    is_elevated = is_admin_or_master(user)
    user_id = user["id"]
    dept = user.get("departamento_chave")
    allowed_protocols = _accessible_protocol_ids_subquery(user)

    scope_branches = [
        and_(
            SessionSnapshot.scope_type == "usuario",
            SessionSnapshot.owner_user_id == user_id,
        ),
        and_(
            SessionSnapshot.scope_type == "protocolo",
            SessionSnapshot.protocol_id.in_(allowed_protocols),
        ),
    ]

    if is_elevated:
        scope_branches.append(SessionSnapshot.scope_type == "departamento")
    elif dept:
        scope_branches.append(
            and_(
                SessionSnapshot.scope_type == "departamento",
                SessionSnapshot.departamento_chave == dept,
            )
        )

    return [
        SessionSnapshot.tenant_key == tenant,
        or_(*scope_branches),
    ]


def create_long_term_memory(
    db,
    *,
    user: dict,
    scope_type: str,
    scope_id: Optional[str],
    categoria: str,
    titulo: str,
    conteudo: str,
    aprovar: bool = True,
    metadata: Optional[dict] = None,
) -> LongTermMemory:
    if scope_type == "global":
        if not is_admin_or_master(user) or "memory:global_manage" not in set(user.get("permissoes") or []):
            raise HTTPException(
                403,
                "Somente ADMIN ou MASTER com permissão memory:global_manage pode criar memórias globais.",
            )
    normalized_scope_id, dept_key, protocol = validate_scope_access(
        db, user, scope_type, scope_id
    )
    agora = utcnow()
    embedding = compute_text_embedding(f"{titulo}\n{conteudo}")
    is_approved = bool(scope_type == "global" and aprovar)
    item = LongTermMemory(
        tenant_key=_user_tenant(user),
        owner_user_id=user["id"],
        departamento_chave=dept_key,
        scope_type=scope_type,
        scope_id=normalized_scope_id,
        protocol_id=protocol.id if protocol else None,
        categoria=categoria,
        titulo=titulo.strip(),
        conteudo=conteudo.strip(),
        metadata_json=metadata or {},
        embedding=embedding,
        aprovada=is_approved,
        aprovada_por_user_id=user["id"] if is_approved else None,
        aprovada_por_role=user.get("papel") if is_approved else None,
        aprovada_em=agora if is_approved else None,
        ativo=True,
        criado_em=agora,
        atualizado_em=agora,
    )
    db.add(item)
    db.flush()
    return item


def search_long_term_memories(
    db,
    *,
    user: dict,
    query: str,
    scope_type: Optional[str] = None,
    scope_id: Optional[str] = None,
    categoria: Optional[str] = None,
    limit: int = 10,
    min_score: float = 0.05,
) -> list[tuple[LongTermMemory, float]]:
    """Aplica isolamento no SQL ANTES de ranquear por similaridade de cosseno."""
    conditions = memory_scope_conditions(user)
    if scope_type:
        if scope_id:
            normalized_id, _, _ = validate_scope_access(db, user, scope_type, scope_id)
            conditions.append(LongTermMemory.scope_id == normalized_id)
        conditions.append(LongTermMemory.scope_type == scope_type)
    if categoria:
        conditions.append(LongTermMemory.categoria == categoria)

    candidates = list(db.scalars(
        select(LongTermMemory)
        .where(*conditions)
        .order_by(LongTermMemory.atualizado_em.desc(), LongTermMemory.id.desc())
        .limit(500)
    ))
    if not candidates:
        return []

    query_vec = compute_text_embedding(query)
    normalized_q = _normalize_text(query)
    query_terms = set(_TOKEN_RE.findall(normalized_q))

    scored: list[tuple[LongTermMemory, float]] = []
    for item in candidates:
        vec = item.embedding if isinstance(item.embedding, list) and item.embedding else compute_text_embedding(f"{item.titulo}\n{item.conteudo}")
        sim = cosine_similarity(query_vec, vec)
        # Pequeno bônus determinístico quando há correspondência lexical exata nos termos
        if query_terms:
            haystack = _normalize_text(f"{item.titulo} {item.conteudo}")
            overlap = sum(1 for term in query_terms if term in haystack) / len(query_terms)
            score = round(min(1.0, sim * 0.8 + overlap * 0.2), 4)
        else:
            score = round(sim, 4)
        if score >= min_score:
            scored.append((item, score))

    scored.sort(key=lambda pair: (pair[1], pair[0].id), reverse=True)
    return scored[:limit]
