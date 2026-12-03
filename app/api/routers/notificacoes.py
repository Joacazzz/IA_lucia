from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select

from ...core.access import protocol_filter
from ...core.security import require_permission
from ...db.database import get_db
from ...db.documents import utcnow
from ...db.models import MentionNotification, Protocol, ProtocolHistory
from ...schemas import MencaoListaOut, MencaoOut

router = APIRouter(prefix="/notificacoes", tags=["Notificações"])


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
