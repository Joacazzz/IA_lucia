"""Serviço de persistência da Central de Notificações (SLA, atribuição, setor e menções)."""
from __future__ import annotations

import datetime as dt
from typing import Iterable

from sqlalchemy import select

from ..db.documents import utcnow
from ..db.models import Protocol, User, UserNotification


def notify_users(
    db,
    *,
    recipient_ids: Iterable[int],
    tenant_key: str,
    tipo: str,
    titulo: str,
    mensagem: str,
    severidade: str = "info",
    protocolo_numero: str | None = None,
    departamento_chave: str | None = None,
    exclude_user_id: int | None = None,
    created_at: dt.datetime | None = None,
) -> list[UserNotification]:
    """Cria notificações persistidas para um conjunto deduplicado de usuários."""
    unique_ids = [
        uid
        for uid in dict.fromkeys(recipient_ids)
        if uid is not None and uid != exclude_user_id
    ]
    if not unique_ids:
        return []
    agora = created_at or utcnow()
    tenant = tenant_key or "default"
    created: list[UserNotification] = []
    for uid in unique_ids:
        item = UserNotification(
            tenant_key=tenant,
            recipient_user_id=uid,
            tipo=tipo,
            severidade=severidade,
            titulo=titulo[:160],
            mensagem=mensagem,
            protocolo_numero=protocolo_numero,
            departamento_chave=departamento_chave,
            created_at=agora,
            read_at=None,
        )
        db.add(item)
        created.append(item)
    return created


def notify_department(
    db,
    *,
    departamento_chave: str,
    tenant_key: str,
    tipo: str,
    titulo: str,
    mensagem: str,
    severidade: str = "info",
    protocolo_numero: str | None = None,
    exclude_user_id: int | None = None,
    include_admins: bool = False,
    created_at: dt.datetime | None = None,
) -> list[UserNotification]:
    """Notifica todos os usuários ativos de um departamento (e opcionalmente admins/masters)."""
    tenant = tenant_key or "default"
    recipient_ids = list(
        db.scalars(
            select(User.id).where(
                User.ativo.is_(True),
                User.tenant_key == tenant,
                User.departamento_chave == departamento_chave,
            )
        )
    )
    if include_admins:
        admin_ids = list(
            db.scalars(
                select(User.id).where(
                    User.ativo.is_(True),
                    User.tenant_key == tenant,
                    User.papel.in_(("admin", "master")),
                )
            )
        )
        recipient_ids.extend(admin_ids)

    return notify_users(
        db,
        recipient_ids=recipient_ids,
        tenant_key=tenant,
        tipo=tipo,
        titulo=titulo,
        mensagem=mensagem,
        severidade=severidade,
        protocolo_numero=protocolo_numero,
        departamento_chave=departamento_chave,
        exclude_user_id=exclude_user_id,
        created_at=created_at,
    )


def notify_sla_event(
    db,
    protocol: Protocol,
    *,
    tipo: str,
    titulo: str,
    mensagem: str,
    severidade: str = "warning",
    include_admins: bool = False,
    created_at: dt.datetime | None = None,
) -> list[UserNotification]:
    """Persiste alerta de SLA / protocolo parado para responsável, setor atual e admins."""
    tenant = protocol.tenant_key or "default"
    recipient_ids: list[int] = []
    if protocol.responsavel_user_id:
        recipient_ids.append(protocol.responsavel_user_id)
    if protocol.departamento_chave:
        recipient_ids.extend(
            db.scalars(
                select(User.id).where(
                    User.ativo.is_(True),
                    User.tenant_key == tenant,
                    User.departamento_chave == protocol.departamento_chave,
                )
            )
        )
    if include_admins:
        recipient_ids.extend(
            db.scalars(
                select(User.id).where(
                    User.ativo.is_(True),
                    User.tenant_key == tenant,
                    User.papel.in_(("admin", "master")),
                )
            )
        )
    return notify_users(
        db,
        recipient_ids=recipient_ids,
        tenant_key=tenant,
        tipo=tipo,
        titulo=titulo,
        mensagem=mensagem,
        severidade=severidade,
        protocolo_numero=protocol.numero,
        departamento_chave=protocol.departamento_chave,
        created_at=created_at,
    )
