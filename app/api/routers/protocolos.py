import datetime as dt
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
from sqlalchemy import false, func, or_, select

from ...core.access import protocol_filter
from ...core.config import settings
from ...core.security import require_permission
from ...db.database import get_db
from ...db.documents import utcnow
from ...db.models import Attendant, Department, Protocol, ProtocolHistory
from ...schemas import (
    AtendenteOut,
    ProtoCreate,
    ProtocoloComentarioIn,
    ProtocoloHistoricoOut,
    ProtocoloOut,
    ProtoUpdate,
    Status,
)
from ...services.realtime import manager

router = APIRouter(prefix="/protocolos", tags=["Protocolos"])
_TZ = ZoneInfo(settings.TIMEZONE)


def _agora() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _registrar_historico(
    db,
    protocolo: Protocol,
    usuario: dict,
    event: str,
    details: dict | None = None,
    comentario: str | None = None,
) -> ProtocolHistory:
    history = ProtocolHistory(
        protocol_id=protocolo.id,
        numero=protocolo.numero,
        event=event,
        details=details or {},
        comentario=comentario,
        actor_id=usuario["id"],
        actor_nome=usuario["nome"],
        actor_role=usuario["papel"],
        created_at=utcnow(),
    )
    db.add(history)
    return history


@router.get("", response_model=list[ProtocoloOut])
def listar(
    response: Response,
    departamento: Optional[str] = None,
    status: Optional[Status] = None,
    meus: bool = False,
    q: Optional[str] = Query(None, max_length=100, description="Busca na descrição ou número"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db=Depends(get_db),
    _user: dict = Depends(require_permission("protocolos.read")),
):
    conditions = []
    if departamento:
        conditions.append(or_(
            Protocol.departamento_origem_chave == departamento,
            Protocol.departamento_chave == departamento,
        ))
    if status:
        conditions.append(Protocol.status == status)
    if q and q.strip():
        termo = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{termo}%"
        conditions.append(or_(
            Protocol.descricao.ilike(pattern, escape="\\"),
            Protocol.numero.ilike(pattern, escape="\\"),
        ))
    conditions.extend(protocol_filter(_user))
    if meus:
        atendente_id = db.scalar(
            select(Attendant.id).where(
                func.lower(Attendant.email) == _user["email"].lower(),
                Attendant.ativo.is_(True),
            )
        )
        conditions.append(
            Protocol.assigned_atendente_id == atendente_id if atendente_id else false()
        )
    response.headers["X-Total-Count"] = str(
        db.scalar(select(func.count()).select_from(Protocol).where(*conditions))
    )
    statement = (
        select(Protocol)
        .where(*conditions)
        .order_by(Protocol.criado_em.desc(), Protocol.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return list(db.scalars(statement))


@router.get("/atendentes-disponiveis", response_model=list[AtendenteOut])
def atendentes_disponiveis(
    departamento: str,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("protocolos.update")),
):
    if _user.get("papel") != "admin" and (
        not _user.get("departamento_chave")
        or departamento != _user["departamento_chave"]
    ):
        raise HTTPException(403, "Você só pode consultar atendentes do seu setor.")
    return list(db.scalars(
        select(Attendant)
        .where(
            Attendant.ativo.is_(True),
            Attendant.departamento_chave == departamento,
        )
        .order_by(Attendant.nome)
    ))


@router.get("/{numero}", response_model=ProtocoloOut)
def buscar(
    numero: str,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("protocolos.read")),
):
    p = db.scalar(
        select(Protocol).where(Protocol.numero == numero, *protocol_filter(_user))
    )
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
    return p


@router.post("", status_code=201, response_model=ProtocoloOut)
def criar(
    body: ProtoCreate,
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("protocolos.create")),
):
    if _user.get("papel") == "admin":
        origem = body.departamento_origem_chave
        if not origem:
            raise HTTPException(400, "Selecione o departamento de origem.")
    else:
        origem = _user.get("departamento_chave")
        if not origem:
            raise HTTPException(403, "Seu usuário precisa pertencer a um departamento.")
        if body.departamento_origem_chave and body.departamento_origem_chave != origem:
            raise HTTPException(403, "A origem deve ser o departamento do seu usuário.")

    if origem == body.departamento_chave:
        raise HTTPException(400, "A origem e o destino devem ser departamentos diferentes.")
    departamentos = list(db.scalars(
        select(Department).where(
            Department.chave.in_([origem, body.departamento_chave]),
            Department.ativo.is_(True),
        )
    ))
    departamentos_por_chave = {item.chave: item for item in departamentos}
    if origem not in departamentos_por_chave or body.departamento_chave not in departamentos_por_chave:
        raise HTTPException(400, "Departamento de origem ou destino inválido/inativo.")
    depto_destino = departamentos_por_chave[body.departamento_chave]

    agora = utcnow()
    p = Protocol(
        numero=None,
        departamento_origem_chave=origem,
        departamento_chave=body.departamento_chave,
        criado_por_user_id=_user["id"],
        criado_por_nome=_user["nome"],
        descricao=body.descricao,
        status="Aberto",
        criado_em=agora,
        atualizado_em=agora,
        sla_horas=depto_destino.sla_horas,
        sla_due_at=(
            agora + dt.timedelta(hours=depto_destino.sla_horas)
            if depto_destino.sla_horas is not None else None
        ),
    )
    db.add(p)
    db.flush()
    p.numero = f"{dt.datetime.now(_TZ):%Y%m%d}-{p.id:04d}"
    _registrar_historico(
        db,
        p,
        _user,
        "created",
        {
            "status": "Aberto",
            "origem": origem,
            "destino": body.departamento_chave,
        },
    )
    db.commit()

    background.add_task(manager.broadcast, {
        "tipo": "novo_protocolo",
        "mensagem": (
            f"Nova solicitação {p.numero}: {departamentos_por_chave[origem].nome} "
            f"→ {depto_destino.nome}"
        ),
        "protocolo": p.numero,
        "departamento": p.departamento_chave,
        "departamentos": [p.departamento_origem_chave, p.departamento_chave],
        "criado_por_user_id": p.criado_por_user_id,
        "timestamp": _agora(),
    })
    return p


@router.patch("/{numero}", response_model=ProtocoloOut)
def atualizar(
    numero: str,
    body: ProtoUpdate,
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("protocolos.update")),
):
    p = db.scalar(
        select(Protocol).where(Protocol.numero == numero, *protocol_filter(_user))
    )
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
    if (
        _user.get("papel") != "admin"
        and p.departamento_chave != _user.get("departamento_chave")
    ):
        raise HTTPException(403, "Somente o departamento de destino pode atualizar o protocolo.")
    campos = body.model_dump(exclude_unset=True)
    atualizacao = {}
    historicos = []
    if campos.get("status") and campos["status"] != p.status:
        atualizacao["status"] = campos["status"]
        historicos.append((
            "status_changed",
            {"de": p.status, "para": campos["status"]},
        ))
        if campos["status"] == "Resolvido":
            atualizacao["resolvido_em"] = utcnow()
        else:
            atualizacao["resolvido_em"] = None
        if campos["status"] == "Cancelado":
            atualizacao["cancelado_em"] = utcnow()
        elif p.status == "Cancelado":
            atualizacao["cancelado_em"] = None
    if campos.get("descricao") and campos["descricao"] != p.descricao:
        atualizacao["descricao"] = campos["descricao"]
        historicos.append(("description_updated", {}))

    desassociar = (
        "assigned_atendente_id" in campos
        and campos["assigned_atendente_id"] is None
    )
    if "assigned_atendente_id" in campos and not desassociar:
        atendente = db.scalar(select(Attendant).where(
            Attendant.id == campos["assigned_atendente_id"],
            Attendant.ativo.is_(True),
            Attendant.departamento_chave == p.departamento_chave,
        ))
        if not atendente:
            raise HTTPException(400, "Atendente inválido, inativo ou de outro setor.")
        if atendente.id != p.assigned_atendente_id:
            atualizacao["assigned_atendente_id"] = atendente.id
            atualizacao["assigned_atendente_nome"] = atendente.nome
            historicos.append((
                "assigned",
                {
                    "de": p.assigned_atendente_nome,
                    "para": atendente.nome,
                },
            ))
    elif desassociar:
        if p.assigned_atendente_id is not None:
            atualizacao["assigned_atendente_id"] = None
            historicos.append((
                "unassigned",
                {"de": p.assigned_atendente_nome},
            ))

    if atualizacao:
        agora = utcnow()
        atualizacao["atualizado_em"] = agora
        if campos.get("status") and campos["status"] != p.status:
            atualizacao["resolvido_em"] = (
                agora if campos["status"] == "Resolvido" else None
            )
            atualizacao["cancelado_em"] = (
                agora if campos["status"] == "Cancelado" else None
            )
        if desassociar and "assigned_atendente_id" in atualizacao:
            atualizacao["assigned_atendente_nome"] = None
        for field, value in atualizacao.items():
            setattr(p, field, value)
        for event, details in historicos:
            _registrar_historico(db, p, _user, event, details)
        db.commit()

    background.add_task(manager.broadcast, {
        "tipo": "protocolo_atualizado",
        "mensagem": f"Protocolo {p.numero} atualizado",
        "protocolo": p.numero,
        "status": p.status,
        "departamento": p.departamento_chave,
        "departamentos": [p.departamento_origem_chave, p.departamento_chave],
        "criado_por_user_id": p.criado_por_user_id,
        "timestamp": _agora(),
    })
    return p


@router.get(
    "/{numero}/historico",
    response_model=list[ProtocoloHistoricoOut],
)
def historico(
    numero: str,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db=Depends(get_db),
    _user: dict = Depends(require_permission("protocolos.read")),
):
    p = db.scalar(
        select(Protocol).where(Protocol.numero == numero, *protocol_filter(_user))
    )
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
    return list(db.scalars(
        select(ProtocolHistory)
        .where(ProtocolHistory.protocol_id == p.id)
        .order_by(ProtocolHistory.created_at.desc(), ProtocolHistory.id.desc())
        .offset(offset)
        .limit(limit)
    ))


@router.post(
    "/{numero}/comentarios",
    status_code=201,
    response_model=ProtocoloHistoricoOut,
)
def comentar(
    numero: str,
    body: ProtocoloComentarioIn,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("protocolos.update")),
):
    p = db.scalar(
        select(Protocol).where(Protocol.numero == numero, *protocol_filter(_user))
    )
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
    comentario = body.comentario.strip()
    if not comentario:
        raise HTTPException(422, "O comentário não pode estar vazio.")
    history = _registrar_historico(db, p, _user, "comment", comentario=comentario)
    db.commit()
    return history
