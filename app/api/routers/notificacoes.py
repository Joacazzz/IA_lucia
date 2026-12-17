from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, update

from ...core.security import ensure_human_user, require_any_permission, require_permission
from ...core.time import utcnow
from ...db.database import get_db
from ...db.models import MentionNotification, Protocol, ProtocolHistory, UserNotification
from ...schemas import MencaoListaOut, MencaoOut, NotificacaoListaOut, NotificacaoOut
from ...services.access_service import protocol_filter

router = APIRouter(prefix="/notificacoes", tags=["Notificações"])


@router.get("", response_model=NotificacaoListaOut)
def listar_notificacoes(
    tipo: Optional[str] = Query(default=None, max_length=40),
    somente_nao_lidas: bool = False,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("protocolos.read", "protocol:own", "protocol:queue")),
):
    ensure_human_user(user)
    tenant = user.get("tenant_key") or "default"
    base = [
        UserNotification.recipient_user_id == user["id"],
        UserNotification.tenant_key == tenant,
    ]
    unread_count = db.scalar(
        select(func.count())
        .select_from(UserNotification)
        .where(*base, UserNotification.read_at.is_(None))
    ) or 0

    conditions = list(base)
    if tipo:
        if tipo == "sla":
            conditions.append(
                UserNotification.tipo.in_(("sla_alerta", "sla_escalonado", "protocolo_parado"))
            )
        else:
            conditions.append(UserNotification.tipo == tipo)
    if somente_nao_lidas:
        conditions.append(UserNotification.read_at.is_(None))

    total = db.scalar(
        select(func.count()).select_from(UserNotification).where(*conditions)
    ) or 0
    rows = list(
        db.scalars(
            select(UserNotification)
            .where(*conditions)
            .order_by(UserNotification.created_at.desc(), UserNotification.id.desc())
            .offset(offset)
            .limit(limit)
        )
    )
    return NotificacaoListaOut(
        items=[NotificacaoOut.model_validate(item) for item in rows],
        unread_count=unread_count,
        total=total,
    )


@router.patch("/{notification_id}/lida", response_model=NotificacaoOut)
def marcar_notificacao_lida(
    notification_id: int,
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("protocolos.read", "protocol:own", "protocol:queue")),
):
    ensure_human_user(user)
    tenant = user.get("tenant_key") or "default"
    item = db.scalar(
        select(UserNotification).where(
            UserNotification.id == notification_id,
            UserNotification.recipient_user_id == user["id"],
            UserNotification.tenant_key == tenant,
        )
    )
    if not item:
        raise HTTPException(404, "Notificação não encontrada.")
    if item.read_at is None:
        item.read_at = utcnow()
        db.commit()
        db.refresh(item)
    return NotificacaoOut.model_validate(item)


@router.post("/marcar-todas-lidas")
def marcar_todas_lidas(
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("protocolos.read", "protocol:own", "protocol:queue")),
):
    ensure_human_user(user)
    tenant = user.get("tenant_key") or "default"
    agora = utcnow()
    result = db.execute(
        update(UserNotification)
        .where(
            UserNotification.recipient_user_id == user["id"],
            UserNotification.tenant_key == tenant,
            UserNotification.read_at.is_(None),
        )
        .values(read_at=agora)
    )
    db.commit()
    return {"atualizadas": result.rowcount or 0}


def _item(notification: MentionNotification, history: ProtocolHistory) -> dict:
    return {
        "id": notification.id,
        "protocolo_numero": history.numero,
        "comentario": history.comentario or "",
        "autor_nome": history.actor_nome,
        "created_at": notification.created_at,
        "read_at": notification.read_at,
    }


@router.get("/mencoes", response_model=MencaoListaOut)
def listar_mencoes(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db=Depends(get_db),
    user: dict = Depends(require_permission("protocolos.read")),
):
    ensure_human_user(user)
    unread_count = db.scalar(
        select(func.count())
        .select_from(MentionNotification)
        .where(
            MentionNotification.recipient_user_id == user["id"],
            MentionNotification.read_at.is_(None),
        )
        .join(ProtocolHistory, ProtocolHistory.id == MentionNotification.history_id)
        .join(Protocol, Protocol.id == ProtocolHistory.protocol_id)
        .where(*protocol_filter(user))
    )
    rows = db.execute(
        select(MentionNotification, ProtocolHistory)
        .join(ProtocolHistory, ProtocolHistory.id == MentionNotification.history_id)
        .join(Protocol, Protocol.id == ProtocolHistory.protocol_id)
        .where(MentionNotification.recipient_user_id == user["id"])
        .where(*protocol_filter(user))
        .order_by(
            MentionNotification.created_at.desc(),
            MentionNotification.id.desc(),
        )
        .offset(offset)
        .limit(limit)
    )
    return MencaoListaOut(
        items=[MencaoOut(**_item(notification, history)) for notification, history in rows],
        unread_count=unread_count or 0,
    )


@router.patch("/mencoes/{notification_id}/lida", response_model=MencaoOut)
def marcar_mencao_lida(
    notification_id: int,
    db=Depends(get_db),
    user: dict = Depends(require_permission("protocolos.read")),
):
    ensure_human_user(user)
    result = db.execute(
        select(MentionNotification, ProtocolHistory)
        .join(ProtocolHistory, ProtocolHistory.id == MentionNotification.history_id)
        .join(Protocol, Protocol.id == ProtocolHistory.protocol_id)
        .where(
            MentionNotification.id == notification_id,
            MentionNotification.recipient_user_id == user["id"],
        )
        .where(*protocol_filter(user))
    )
    record = result.first()
    if not record:
        raise HTTPException(404, "Menção não encontrada.")
    notification, history = record
    if notification.read_at is None:
        notification.read_at = utcnow()
        db.commit()
    return MencaoOut(**_item(notification, history))
