"""Camada de serviço de memória com injeção silenciosa, aprovação global e auditoria MASTER."""
import datetime as dt
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import select

from ...core.rbac import is_admin_or_master, is_master
from ...core.time import utcnow
from ...db.models import LongTermMemory, SessionSnapshot
from .embeddings import compute_text_embedding, cosine_similarity
from .long_term import _user_tenant, validate_scope_access
from .short_term import short_term_memory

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
