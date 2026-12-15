"""Atribuição automática de protocolos por menor carga entre operadores disponíveis."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import func, select

from ..db.models import Protocol, Role, User

AVAILABLE_PRESENCE_STATUSES = frozenset({"disponivel", "home_office"})
_FALLBACK_QUEUE_ROLES = frozenset({"operator", "atendente", "admin", "master"})
_QUEUE_PERMISSIONS = frozenset({"protocol:queue", "protocolos.update"})
_EPOCH = dt.datetime(1970, 1, 1)


def _eligible_role_keys(db) -> set[str]:
    roles = list(db.scalars(select(Role).where(Role.ativo.is_(True))))
    eligible = {
        role.chave
        for role in roles
        if set(role.permissoes or []) & _QUEUE_PERMISSIONS
    }
    return eligible or set(_FALLBACK_QUEUE_ROLES)


def select_least_loaded_assignee(
    db,
    *,
    departamento_chave: str,
    tenant_key: str = "default",
) -> User | None:
    """Escolhe o operador disponível do setor com menor número de protocolos ativos.

    Critérios:
    1. Usuário ativo, aprovado, pertencente ao tenant e ao setor de destino.
    2. Papel com permissão de operação na fila (``protocol:queue`` ou ``protocolos.update``).
    3. Status de presença disponível (``disponivel`` ou ``home_office``).
    4. Ordenação por ``(protocolos_ativos, ultima_atividade, user.id)`` para balancear
       a carga e desempatar em estilo round-robin.
    """
    if not departamento_chave:
        return None

    role_keys = _eligible_role_keys(db)
    candidates = list(
        db.scalars(
            select(User).where(
                User.ativo.is_(True),
                User.pendente_aprovacao.is_(False),
                User.tenant_key == (tenant_key or "default"),
                User.departamento_chave == departamento_chave,
                User.status_presenca.in_(AVAILABLE_PRESENCE_STATUSES),
                User.papel.in_(role_keys),
            )
        )
    )
    if not candidates:
        return None

    candidate_ids = [user.id for user in candidates]
    load_rows = db.execute(
        select(
            Protocol.responsavel_user_id,
            func.count(Protocol.id),
            func.max(Protocol.atualizado_em),
        )
        .where(
            Protocol.tenant_key == (tenant_key or "default"),
            Protocol.responsavel_user_id.in_(candidate_ids),
            Protocol.status.notin_(("Resolvido", "Cancelado")),
            Protocol.workflow_state != "CONCLUIDO",
            Protocol.arquivado.is_(False),
        )
        .group_by(Protocol.responsavel_user_id)
    ).all()

    stats: dict[int, tuple[int, dt.datetime]] = {
        uid: (int(count or 0), last_at or _EPOCH)
        for uid, count, last_at in load_rows
        if uid is not None
    }

    return min(
        candidates,
        key=lambda user: (
            stats.get(user.id, (0, _EPOCH))[0],
            stats.get(user.id, (0, _EPOCH))[1],
            user.id,
        ),
    )
