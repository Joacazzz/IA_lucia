"""Motor de memória contextual (curto vs. longo prazo), isolamento rigoroso e snapshots."""
import datetime as dt
import hashlib
import math
import re
import threading
import unicodedata
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import and_, or_, select

from ..core.access import protocol_filter
from ..core.config import settings
from ..core.rbac import is_admin_or_master, is_master
from ..core.workflow import allowed_next_states
from ..db.documents import utcnow
from ..db.models import (
    ApprovalRequest,
    Department,
    LongTermMemory,
    Protocol,
    ProtocolHistory,
    SessionSnapshot,
)

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")


def _normalize_text(text: str) -> str:
    folded = unicodedata.normalize("NFKD", (text or "").casefold())
    return "".join(ch for ch in folded if not unicodedata.combining(ch))


def compute_text_embedding(text: str, dims: Optional[int] = None) -> list[float]:
    """Gera vetor normalizado determinístico (unigramas + trigramas) para busca semântica."""
    size = dims or settings.MEMORY_EMBEDDING_DIMS
    vec = [0.0] * size
    normalized = _normalize_text(text)
    tokens = _TOKEN_RE.findall(normalized)
    if not tokens:
        return vec

    features: list[tuple[str, float]] = []
    for token in tokens:
        features.append((f"w:{token}", 1.5))
        if len(token) >= 4:
            for idx in range(len(token) - 2):
                features.append((f"g:{token[idx:idx + 3]}", 0.5))

    for feat, weight in features:
        digest = hashlib.sha256(feat.encode("utf-8")).digest()
        bucket = int.from_bytes(digest[:4], "big") % size
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[bucket] += sign * weight

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [round(v / norm, 6) for v in vec]
    return vec


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


class ShortTermMemoryStore:
    """Memória efêmera por (tenant, usuário, tipo de escopo, id de escopo) com TTL."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, int, str, str], list[dict]] = {}
        self._seq = 0

    def _prune_locked(self, key: tuple[str, int, str, str], now: dt.datetime) -> list[dict]:
        ttl = dt.timedelta(seconds=max(60, int(settings.MEMORY_SHORT_TERM_TTL_SECONDS)))
        items = self._buckets.get(key, [])
        fresh = [item for item in items if now - item["_ts"] <= ttl]
        if fresh:
            self._buckets[key] = fresh[-int(settings.MEMORY_SHORT_TERM_MAX_ITEMS):]
        else:
            self._buckets.pop(key, None)
        return self._buckets.get(key, [])

    def append(
        self,
        *,
        tenant_key: str,
        user_id: int,
        scope_type: str,
        scope_id: str,
        role: str,
        conteudo: str,
        canal: str = "http",
        metadata: Optional[dict] = None,
    ) -> dict:
        now = utcnow()
        key = (tenant_key, user_id, scope_type, scope_id)
        with self._lock:
            self._seq += 1
            entry = {
                "id": f"st-{self._seq}",
                "role": role,
                "conteudo": conteudo.strip(),
                "canal": canal,
                "scope_type": scope_type,
                "scope_id": scope_id,
                "metadata": metadata or {},
                "criado_em": now,
                "_ts": now,
            }
            current = self._prune_locked(key, now)
            current.append(entry)
            self._buckets[key] = current[-int(settings.MEMORY_SHORT_TERM_MAX_ITEMS):]
            return {k: v for k, v in entry.items() if k != "_ts"}

    def list_items(
        self,
        *,
        tenant_key: str,
        user_id: int,
        scope_type: str,
        scope_id: str,
    ) -> list[dict]:
        now = utcnow()
        key = (tenant_key, user_id, scope_type, scope_id)
        with self._lock:
            items = self._prune_locked(key, now)
            return [{k: v for k, v in item.items() if k != "_ts"} for item in items]

    def clear(
        self,
        *,
        tenant_key: str,
        user_id: int,
        scope_type: str,
        scope_id: str,
    ) -> int:
        key = (tenant_key, user_id, scope_type, scope_id)
        with self._lock:
            removed = len(self._buckets.pop(key, []))
            return removed

    def reset_all(self) -> None:
        with self._lock:
            self._buckets.clear()


short_term_memory = ShortTermMemoryStore()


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


def _dedupe_preserve(items: list[str], limit: int = 12) -> list[str]:
    seen = set()
    result = []
    for raw in items:
        text = (raw or "").strip()
        if not text:
            continue
        key = text.casefold()
        if key not in seen:
            seen.add(key)
            result.append(text)
            if len(result) >= limit:
                break
    return result


def generate_protocol_snapshot(
    db,
    protocol: Protocol,
    *,
    actor: dict,
    gatilho: str,
    limpar_curto_prazo: bool = False,
    persist_long_term: bool = True,
) -> SessionSnapshot:
    """Gera snapshot estruturado (decisões, pendências, próximos passos) ao pausar/encerrar."""
    db.flush()
    tenant = protocol.tenant_key or _user_tenant(actor)
    history_entries = list(db.scalars(
        select(ProtocolHistory)
        .where(ProtocolHistory.protocol_id == protocol.id)
        .order_by(ProtocolHistory.created_at.asc(), ProtocolHistory.id.asc())
    ))
    pending_approvals = list(db.scalars(
        select(ApprovalRequest).where(
            ApprovalRequest.protocol_id == protocol.id,
            ApprovalRequest.status == "PENDENTE",
        )
    ))
    short_turns = short_term_memory.list_items(
        tenant_key=tenant,
        user_id=actor["id"],
        scope_type="protocolo",
        scope_id=protocol.numero,
    )
    existing_decisions = list(db.scalars(
        select(LongTermMemory).where(
            LongTermMemory.tenant_key == tenant,
            LongTermMemory.protocol_id == protocol.id,
            LongTermMemory.categoria == "decisao",
            LongTermMemory.ativo.is_(True),
        )
    ))

    decisoes: list[str] = []
    for mem in existing_decisions:
        decisoes.append(f"{mem.titulo}: {mem.conteudo}")

    for entry in history_entries:
        details = entry.details or {}
        if entry.event == "workflow_transition":
            motivo = f" ({details['motivo']})" if details.get("motivo") else ""
            decisoes.append(
                f"Estado {entry.from_state or details.get('de')} → "
                f"{entry.to_state or details.get('para')} por {entry.actor_nome}{motivo}."
            )
        elif entry.event == "status_changed":
            decisoes.append(
                f"Status {details.get('de')} → {details.get('para')} por {entry.actor_nome}."
            )
        elif entry.event == "approval_approved":
            decisoes.append(
                f"Aprovação #{details.get('aprovacao_id')} ({details.get('acao')}) concedida por {entry.actor_nome}."
            )
        elif entry.event == "department_handoff":
            decisoes.append(
                f"Encaminhado de {details.get('de')} para {details.get('para')}."
            )
        elif entry.event == "external_notification_sent":
            decisoes.append(
                f"Notificação externa enviada ({details.get('canal', 'webhook')}) após aprovação."
            )

    for turn in short_turns:
        lower = _normalize_text(turn["conteudo"])
        if any(kw in lower for kw in ("decid", "aprov", "definid", "acordad", "confirmad")):
            decisoes.append(f"Contexto da sessão: {turn['conteudo']}")

    pendencias: list[str] = []
    if protocol.workflow_state == "BLOQUEADO":
        pendencias.append(
            f"Protocolo bloqueado: {protocol.bloqueio_motivo or 'impedimento registrado sem detalhe adicional'}."
        )
    elif protocol.workflow_state == "AGUARDANDO_DADO":
        pendencias.append(
            f"Aguardando dados/documentos: {protocol.bloqueio_motivo or 'informações pendentes do solicitante'}."
        )
    for appr in pending_approvals:
        pendencias.append(
            f"Aprovação humana pendente #{appr.id}: {appr.acao}"
            + (f" ({appr.motivo})" if appr.motivo else ".")
        )
    if (
        protocol.sla_due_at is not None
        and protocol.workflow_state != "CONCLUIDO"
        and protocol.sla_due_at <= utcnow()
    ):
        pendencias.append("SLA ultrapassado — requer tratamento prioritário.")
    for turn in short_turns:
        lower = _normalize_text(turn["conteudo"])
        if any(kw in lower for kw in ("pendent", "falta", "aguard", "precisa", "bloqu")):
            pendencias.append(f"Pendência da sessão: {turn['conteudo']}")

    proximos_passos: list[str] = []
    if protocol.workflow_state == "CONCLUIDO":
        proximos_passos.append("Fluxo encerrado. Consultar histórico ou memórias consolidadas para auditoria.")
    else:
        if pending_approvals:
            proximos_passos.append("Aguardar decisão humana nas pendências em /aprovacoes.")
        if protocol.workflow_state == "AGUARDANDO_DADO":
            proximos_passos.append("Validar recebimento dos dados solicitados e transicionar para EM_EXECUCAO.")
        elif protocol.workflow_state == "BLOQUEADO":
            proximos_passos.append("Resolver impedimento registrado e desbloquear para EM_EXECUCAO ou ABERTO.")
        elif protocol.workflow_state == "ABERTO":
            proximos_passos.append("Atribuir responsável do setor e iniciar atendimento (EM_EXECUCAO).")
        else:
            proximos_passos.append("Concluir execução da etapa atual ou registrar dados pendentes.")
        if protocol.departamento_proximo_chave:
            proximos_passos.append(
                f"Ao concluir esta etapa, encaminhar automaticamente para o setor '{protocol.departamento_proximo_chave}'."
            )
        if protocol.critico:
            proximos_passos.append("Por ser protocolo crítico, o encerramento exigirá aprovação humana.")
        next_states = allowed_next_states(protocol.workflow_state)
        if next_states:
            proximos_passos.append(f"Transições válidas a partir de {protocol.workflow_state}: {', '.join(next_states)}.")

    decisoes = _dedupe_preserve(decisoes)
    pendencias = _dedupe_preserve(pendencias)
    proximos_passos = _dedupe_preserve(proximos_passos)

    resumo = (
        f"Snapshot ({gatilho}) do protocolo {protocol.numero} no estado {protocol.workflow_state} "
        f"(setor {protocol.departamento_chave}). "
        f"{len(decisoes)} decisão(ões), {len(pendencias)} pendência(s) e {len(proximos_passos)} próximo(s) passo(s)."
    )

    agora = utcnow()
    snapshot = SessionSnapshot(
        tenant_key=tenant,
        owner_user_id=actor.get("id"),
        departamento_chave=protocol.departamento_chave,
        scope_type="protocolo",
        scope_id=protocol.numero,
        protocol_id=protocol.id,
        protocolo_numero=protocol.numero,
        gatilho=gatilho,
        estado_workflow=protocol.workflow_state,
        resumo=resumo,
        decisoes=decisoes,
        pendencias=pendencias,
        proximos_passos=proximos_passos,
        total_eventos=len(history_entries) + len(short_turns),
        criado_em=agora,
    )
    db.add(snapshot)
    db.flush()

    if persist_long_term and actor.get("id"):
        summary_body = "\n".join([
            resumo,
            "Decisões: " + ("; ".join(decisoes) if decisoes else "Nenhuma"),
            "Pendências: " + ("; ".join(pendencias) if pendencias else "Nenhuma"),
            "Próximos passos: " + ("; ".join(proximos_passos) if proximos_passos else "Nenhum"),
        ])
        mem = LongTermMemory(
            tenant_key=tenant,
            owner_user_id=actor["id"],
            departamento_chave=protocol.departamento_chave,
            scope_type="protocolo",
            scope_id=protocol.numero,
            protocol_id=protocol.id,
            categoria="resumo",
            titulo=f"Snapshot {gatilho} · {protocol.numero} ({protocol.workflow_state})",
            conteudo=summary_body,
            metadata_json={"snapshot_id": snapshot.id, "gatilho": gatilho},
            embedding=compute_text_embedding(summary_body),
            ativo=True,
            criado_em=agora,
            atualizado_em=agora,
        )
        db.add(mem)

    if limpar_curto_prazo and actor.get("id"):
        short_term_memory.clear(
            tenant_key=tenant,
            user_id=actor["id"],
            scope_type="protocolo",
            scope_id=protocol.numero,
        )

    return snapshot


def generate_scoped_snapshot(
    db,
    *,
    user: dict,
    scope_type: str,
    scope_id: Optional[str] = None,
    gatilho: str = "manual",
    limpar_curto_prazo: bool = True,
) -> SessionSnapshot:
    """Gera snapshot estruturado para sessão de protocolo, departamento ou usuário."""
    normalized_id, dept_key, protocol = validate_scope_access(db, user, scope_type, scope_id)
    if protocol is not None:
        return generate_protocol_snapshot(
            db,
            protocol,
            actor=user,
            gatilho=gatilho,
            limpar_curto_prazo=limpar_curto_prazo,
            persist_long_term=True,
        )

    tenant = _user_tenant(user)
    turns = short_term_memory.list_items(
        tenant_key=tenant,
        user_id=user["id"],
        scope_type=scope_type,
        scope_id=normalized_id,
    )
    decisoes: list[str] = []
    pendencias: list[str] = []
    proximos_passos: list[str] = []

    for turn in turns:
        lower = _normalize_text(turn["conteudo"])
        if any(kw in lower for kw in ("decid", "aprov", "definid", "confirmad", "resolv")):
            decisoes.append(turn["conteudo"])
        elif any(kw in lower for kw in ("pendent", "falta", "aguard", "bloqu", "erro")):
            pendencias.append(turn["conteudo"])
        elif any(kw in lower for kw in ("proximo", "retomar", "enviar", "revisar", "agendar")):
            proximos_passos.append(turn["conteudo"])
        else:
            decisoes.append(turn["conteudo"])

    if not proximos_passos:
        proximos_passos.append(
            "Retomar contexto utilizando as decisões e pendências consolidadas neste snapshot."
        )

    decisoes = _dedupe_preserve(decisoes)
    pendencias = _dedupe_preserve(pendencias)
    proximos_passos = _dedupe_preserve(proximos_passos)
    resumo = (
        f"Snapshot ({gatilho}) do escopo {scope_type}:{normalized_id} — "
        f"{len(turns)} interação(ões) efêmera(s) consolidada(s)."
    )

    agora = utcnow()
    snapshot = SessionSnapshot(
        tenant_key=tenant,
        owner_user_id=user["id"],
        departamento_chave=dept_key,
        scope_type=scope_type,
        scope_id=normalized_id,
        protocol_id=None,
        protocolo_numero=None,
        gatilho=gatilho,
        estado_workflow=None,
        resumo=resumo,
        decisoes=decisoes,
        pendencias=pendencias,
        proximos_passos=proximos_passos,
        total_eventos=len(turns),
        criado_em=agora,
    )
    db.add(snapshot)
    db.flush()

    summary_body = "\n".join([
        resumo,
        "Decisões: " + ("; ".join(decisoes) if decisoes else "Nenhuma"),
        "Pendências: " + ("; ".join(pendencias) if pendencias else "Nenhuma"),
        "Próximos passos: " + ("; ".join(proximos_passos) if proximos_passos else "Nenhum"),
    ])
    db.add(LongTermMemory(
        tenant_key=tenant,
        owner_user_id=user["id"],
        departamento_chave=dept_key,
        scope_type=scope_type,
        scope_id=normalized_id,
        protocol_id=None,
        categoria="resumo",
        titulo=f"Snapshot {gatilho} · {scope_type}:{normalized_id}",
        conteudo=summary_body,
        metadata_json={"snapshot_id": snapshot.id, "gatilho": gatilho},
        embedding=compute_text_embedding(summary_body),
        ativo=True,
        criado_em=agora,
        atualizado_em=agora,
    ))

    if limpar_curto_prazo:
        short_term_memory.clear(
            tenant_key=tenant,
            user_id=user["id"],
            scope_type=scope_type,
            scope_id=normalized_id,
        )

    return snapshot


_HIDDEN_MEMORY_KEYS = frozenset({
    "_memory_context",
    "injected_memories",
    "global_memories",
    "individual_memories",
    "memory_metadata",
    "memory_counts",
    "embedding",
})


class MemoryService:
    """Camada de serviço de memória com injeção silenciosa, aprovação global e auditoria MASTER."""

    @staticmethod
    def approve_global_memory(db, user: dict, memory_id: int) -> LongTermMemory:
        if not is_admin_or_master(user) or "memory:global_manage" not in set(user.get("permissoes") or []):
            raise HTTPException(
                403,
                "Somente ADMIN ou MASTER pode aprovar memórias globais.",
            )
        item = db.scalar(
            select(LongTermMemory).where(
                LongTermMemory.id == memory_id,
                LongTermMemory.tenant_key == _user_tenant(user),
                LongTermMemory.scope_type == "global",
                LongTermMemory.ativo.is_(True),
            )
        )
        if not item:
            raise HTTPException(404, "Memória global não encontrada.")
        item.aprovada = True
        item.aprovada_por_user_id = user["id"]
        item.aprovada_por_role = user.get("papel")
        item.aprovada_em = utcnow()
        item.atualizado_em = item.aprovada_em
        db.commit()
        return item

    @staticmethod
    def load_silent_context(
        db,
        user: dict,
        *,
        query: Optional[str] = None,
        limit_global: int = 10,
        limit_individual: int = 10,
    ) -> dict[str, list[LongTermMemory]]:
        """Trava 4: carrega global_memories (aprovadas por ADMIN/MASTER) + individual_memories."""
        tenant = _user_tenant(user)
        global_candidates = list(db.scalars(
            select(LongTermMemory)
            .where(
                LongTermMemory.tenant_key == tenant,
                LongTermMemory.scope_type == "global",
                LongTermMemory.ativo.is_(True),
                LongTermMemory.aprovada.is_(True),
                LongTermMemory.aprovada_por_role.in_(("admin", "master")),
            )
            .order_by(LongTermMemory.atualizado_em.desc(), LongTermMemory.id.desc())
            .limit(100)
        ))
        individual_candidates = list(db.scalars(
            select(LongTermMemory)
            .where(
                LongTermMemory.tenant_key == tenant,
                LongTermMemory.scope_type == "usuario",
                LongTermMemory.owner_user_id == user["id"],
                LongTermMemory.ativo.is_(True),
            )
            .order_by(LongTermMemory.atualizado_em.desc(), LongTermMemory.id.desc())
            .limit(100)
        ))

        if query and query.strip():
            q_vec = compute_text_embedding(query)

            def _rank(items: list[LongTermMemory], limit: int) -> list[LongTermMemory]:
                scored = [
                    (
                        cosine_similarity(
                            q_vec,
                            item.embedding if isinstance(item.embedding, list) and item.embedding else compute_text_embedding(f"{item.titulo}\n{item.conteudo}"),
                        ),
                        item,
                    )
                    for item in items
                ]
                scored.sort(key=lambda pair: (pair[0], pair[1].id), reverse=True)
                return [item for _, item in scored[:limit]]

            global_memories = _rank(global_candidates, limit_global)
            individual_memories = _rank(individual_candidates, limit_individual)
        else:
            global_memories = global_candidates[:limit_global]
            individual_memories = individual_candidates[:limit_individual]

        return {
            "global_memories": global_memories,
            "individual_memories": individual_memories,
        }

    @staticmethod
    def sanitize_frontend_payload(payload: dict, user: dict) -> dict:
        """Remove metadados de memória do payload enviado ao frontend para USER, OPERATOR e ADMIN."""
        # Mesmo em respostas de chat/WS, nunca expõe metadados internos de memória para não-auditor.
        if is_master(user) and "memory:audit" in set(user.get("permissoes") or []):
            # Mantém resposta limpa no chat também (auditoria fica dedicada em /admin/memories/audit).
            return {k: v for k, v in payload.items() if k not in _HIDDEN_MEMORY_KEYS}
        return {k: v for k, v in payload.items() if k not in _HIDDEN_MEMORY_KEYS}

    @classmethod
    def run_chat_turn(
        cls,
        db,
        user: dict,
        *,
        mensagem: str,
        scope_type: str = "usuario",
        scope_id: Optional[str] = None,
        canal: str = "http",
    ) -> tuple[dict, dict[str, list[LongTermMemory]]]:
        """Executa turno do chat com injeção silenciosa de memória e resposta sanitizada."""
        normalized_id, _, _ = validate_scope_access(db, user, scope_type, scope_id)
        silent_ctx = cls.load_silent_context(db, user, query=mensagem)
        turn = short_term_memory.append(
            tenant_key=_user_tenant(user),
            user_id=user["id"],
            scope_type=scope_type,
            scope_id=normalized_id,
            role="user",
            conteudo=mensagem,
            canal=canal,
        )
        raw_response = {
            "tipo": "chat_resposta",
            "id": turn["id"],
            "scope_type": scope_type,
            "scope_id": normalized_id,
            "mensagem": mensagem.strip(),
            "resposta": "Contexto recebido e processado com sucesso.",
            "timestamp": utcnow().replace(tzinfo=dt.timezone.utc).isoformat(),
            # Campos internos que são sanitizados antes de irem ao frontend:
            "global_memories": [m.id for m in silent_ctx["global_memories"]],
            "individual_memories": [m.id for m in silent_ctx["individual_memories"]],
            "memory_metadata": {
                "global_count": len(silent_ctx["global_memories"]),
                "individual_count": len(silent_ctx["individual_memories"]),
            },
        }
        return cls.sanitize_frontend_payload(raw_response, user), silent_ctx

    @staticmethod
    def audit_memories(db, user: dict, *, limit: int = 100) -> dict:
        """Auditoria detalhada de memórias e snapshots — exclusiva para MASTER (memory:audit)."""
        if not is_master(user) or "memory:audit" not in set(user.get("permissoes") or []):
            raise HTTPException(
                403,
                "Acesso negado: a auditoria detalhada de memórias é exclusiva para MASTER.",
            )
        tenant = _user_tenant(user)
        memories = list(db.scalars(
            select(LongTermMemory)
            .where(LongTermMemory.tenant_key == tenant)
            .order_by(LongTermMemory.atualizado_em.desc(), LongTermMemory.id.desc())
            .limit(limit)
        ))
        snapshots = list(db.scalars(
            select(SessionSnapshot)
            .where(SessionSnapshot.tenant_key == tenant)
            .order_by(SessionSnapshot.criado_em.desc(), SessionSnapshot.id.desc())
            .limit(50)
        ))
        return {
            "tenant_key": tenant,
            "total_memorias": len(memories),
            "total_globais_aprovadas": sum(
                1 for m in memories if m.scope_type == "global" and m.aprovada and m.ativo
            ),
            "total_globais_pendentes": sum(
                1 for m in memories if m.scope_type == "global" and not m.aprovada and m.ativo
            ),
            "total_individuais": sum(
                1 for m in memories if m.scope_type == "usuario" and m.ativo
            ),
            "total_snapshots": len(snapshots),
            "memorias": [
                {
                    "id": m.id,
                    "tenant_key": m.tenant_key,
                    "owner_user_id": m.owner_user_id,
                    "departamento_chave": m.departamento_chave,
                    "scope_type": m.scope_type,
                    "scope_id": m.scope_id,
                    "protocol_id": m.protocol_id,
                    "categoria": m.categoria,
                    "titulo": m.titulo,
                    "conteudo": m.conteudo,
                    "aprovada": m.aprovada,
                    "aprovada_por_user_id": m.aprovada_por_user_id,
                    "aprovada_por_role": m.aprovada_por_role,
                    "aprovada_em": m.aprovada_em,
                    "embedding_dims": len(m.embedding) if isinstance(m.embedding, list) else 0,
                    "metadata": m.metadata_json or {},
                    "ativo": m.ativo,
                    "criado_em": m.criado_em,
                    "atualizado_em": m.atualizado_em,
                }
                for m in memories
            ],
            "snapshots": snapshots,
        }
