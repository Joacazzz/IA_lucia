import datetime as dt
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
from sqlalchemy import func, or_, select

from ...core.access import protocol_departments, protocol_filter
from ...core.config import settings
from ...core.security import require_permission
from ...db.database import get_db
from ...db.documents import utcnow
from ...db.models import (
    Department,
    MentionNotification,
    Protocol,
    ProtocolHistory,
    User,
)
from ...schemas import (
    ProtoCreate,
    ProtocoloComentarioIn,
    ProtocoloHistoricoOut,
    ProtocoloOut,
    ProtoUpdate,
    Status,
    UsuarioOut,
)
from ...services.realtime import manager

router = APIRouter(prefix="/protocolos", tags=["Protocolos"])
_TZ = ZoneInfo(settings.TIMEZONE)
_TRANSICOES_STATUS = {
    "Aberto": {"Em andamento", "Resolvido", "Cancelado"},
    "Em andamento": {"Aberto", "Resolvido", "Cancelado"},
    "Resolvido": set(),
    "Cancelado": set(),
}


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


def _usuarios_mencionaveis(db, protocolo: Protocol) -> list[User]:
    departamentos = protocol_departments(protocolo)
    return list(db.scalars(
        select(User)
        .where(
            User.ativo.is_(True),
            or_(
                User.papel == "admin",
                User.id == protocolo.criado_por_user_id,
                User.departamento_chave.in_(departamentos),
            ),
        )
        .order_by(User.nome, User.id)
    ))


@router.get("", response_model=list[ProtocoloOut])
def listar(
    response: Response,
    departamento: Optional[str] = None,
    status: Optional[Status] = None,
    meus: bool = False,
    atrasados: bool = False,
    ordenar: Literal["atualizacao", "sla"] = "atualizacao",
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
            Protocol.departamento_proximo_chave == departamento,
            Protocol.departamento_anterior_chave == departamento,
        ))
    if status:
        conditions.append(Protocol.status == status)
    if atrasados:
        conditions.extend((
            Protocol.status.notin_(("Resolvido", "Cancelado")),
            Protocol.sla_due_at.is_not(None),
            Protocol.sla_due_at < utcnow(),
        ))
    if q and q.strip():
        termo = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{termo}%"
        conditions.append(or_(
            Protocol.descricao.ilike(pattern, escape="\\"),
            Protocol.numero.ilike(pattern, escape="\\"),
        ))
    conditions.extend(protocol_filter(_user))
    if meus:
        conditions.append(Protocol.responsavel_user_id == _user["id"])
    response.headers["X-Total-Count"] = str(
        db.scalar(select(func.count()).select_from(Protocol).where(*conditions))
    )
    order = (
        (Protocol.sla_due_at.is_(None), Protocol.sla_due_at.asc(), Protocol.atualizado_em.desc(), Protocol.id.desc())
        if ordenar == "sla"
        else (Protocol.atualizado_em.desc(), Protocol.id.desc())
    )
    statement = (
        select(Protocol)
        .where(*conditions)
        .order_by(*order)
        .offset(offset)
        .limit(limit)
    )
    return list(db.scalars(statement))


@router.get("/{numero}/mencionaveis", response_model=list[UsuarioOut])
def usuarios_mencionaveis(
    numero: str,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("protocolos.read")),
):
    protocolo = db.scalar(
        select(Protocol).where(Protocol.numero == numero, *protocol_filter(_user))
    )
    if not protocolo:
        raise HTTPException(404, "Protocolo não encontrado.")
    return _usuarios_mencionaveis(db, protocolo)


@router.get("/responsaveis-disponiveis", response_model=list[UsuarioOut])
def responsaveis_disponiveis(
    departamento: str,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("protocolos.update")),
):
    if _user.get("papel") != "admin" and (
        not _user.get("departamento_chave")
        or departamento != _user["departamento_chave"]
    ):
        raise HTTPException(403, "Você só pode consultar usuários do seu setor.")
    return list(db.scalars(
        select(User)
        .where(
            User.ativo.is_(True),
            User.departamento_chave == departamento,
        )
        .order_by(User.nome)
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

    proximo = body.departamento_proximo_chave or None
    departamentos_solicitados = [origem, body.departamento_chave]
    if proximo:
        departamentos_solicitados.append(proximo)
    if len(set(departamentos_solicitados)) != len(departamentos_solicitados):
        raise HTTPException(
            400,
            "Origem, destino e próximo setor devem ser diferentes.",
        )
    departamentos = list(db.scalars(
        select(Department).where(
            Department.chave.in_(departamentos_solicitados),
            Department.ativo.is_(True),
        )
    ))
    departamentos_por_chave = {item.chave: item for item in departamentos}
    if len(departamentos_por_chave) != len(departamentos_solicitados):
        raise HTTPException(400, "Departamento de origem ou destino inválido/inativo.")
    depto_destino = departamentos_por_chave[body.departamento_chave]

    agora = utcnow()
    p = Protocol(
        numero=None,
        departamento_origem_chave=origem,
        departamento_chave=body.departamento_chave,
        departamento_proximo_chave=proximo,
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
            "proximo": proximo,
        },
    )
    db.commit()

    background.add_task(manager.broadcast, {
        "tipo": "novo_protocolo",
        "mensagem": (
            f"Nova solicitação {p.numero}: {departamentos_por_chave[origem].nome} "
            f"→ {depto_destino.nome}"
            + (
                f" → {departamentos_por_chave[proximo].nome}"
                if proximo else ""
            )
        ),
        "protocolo": p.numero,
        "departamento": p.departamento_chave,
        "departamentos": list(protocol_departments(p)),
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
    departamento_seguinte = None
    if campos.get("status") and campos["status"] != p.status:
        if campos["status"] not in _TRANSICOES_STATUS.get(p.status, set()):
            raise HTTPException(
                409,
                f"Não é permitido alterar o status de {p.status} para {campos['status']}.",
            )
        atualizacao["status"] = campos["status"]
        historicos.append((
            "status_changed",
            {"de": p.status, "para": campos["status"]},
        ))
        if campos["status"] == "Resolvido" and p.departamento_proximo_chave:
            departamento_seguinte = db.scalar(
                select(Department).where(
                    Department.chave == p.departamento_proximo_chave,
                    Department.ativo.is_(True),
                )
            )
            if not departamento_seguinte:
                raise HTTPException(
                    409,
                    "O próximo setor está inativo; reative-o antes de concluir esta etapa.",
                )
    if campos.get("descricao") and campos["descricao"] != p.descricao:
        atualizacao["descricao"] = campos["descricao"]
        historicos.append(("description_updated", {}))

    desassociar = (
        "responsavel_user_id" in campos
        and campos["responsavel_user_id"] is None
    )
    if "responsavel_user_id" in campos and not desassociar:
        responsavel = db.scalar(select(User).where(
            User.id == campos["responsavel_user_id"],
            User.ativo.is_(True),
            User.departamento_chave == p.departamento_chave,
        ))
        if not responsavel:
            raise HTTPException(400, "Responsável inválido, inativo ou de outro setor.")
        if responsavel.id != p.responsavel_user_id:
            atualizacao["responsavel_user_id"] = responsavel.id
            atualizacao["responsavel_nome"] = responsavel.nome
            historicos.append((
                "assigned",
                {
                    "de": p.responsavel_nome,
                    "para": responsavel.nome,
                },
            ))
    elif desassociar:
        if p.responsavel_user_id is not None:
            atualizacao["responsavel_user_id"] = None
            historicos.append((
                "unassigned",
                {"de": p.responsavel_nome},
            ))

    if departamento_seguinte:
        if (
            (p.responsavel_user_id or atualizacao.get("responsavel_user_id"))
            and not any(event == "unassigned" for event, _ in historicos)
        ):
            historicos.append((
                "unassigned",
                {"de": atualizacao.get("responsavel_nome", p.responsavel_nome)},
            ))
        atualizacao.update({
            "status": "Aberto",
            "departamento_anterior_chave": p.departamento_chave,
            "departamento_chave": departamento_seguinte.chave,
            "departamento_proximo_chave": None,
            "responsavel_user_id": None,
            "responsavel_nome": None,
            "sla_horas": departamento_seguinte.sla_horas,
        })
        historicos.append((
            "department_handoff",
            {
                "de": p.departamento_chave,
                "para": departamento_seguinte.chave,
                "setor_nome": departamento_seguinte.nome,
            },
        ))

    if atualizacao:
        agora = utcnow()
        atualizacao["atualizado_em"] = agora
        if "status" in atualizacao:
            atualizacao["resolvido_em"] = (
                agora
                if atualizacao["status"] == "Resolvido"
                and not departamento_seguinte
                else None
            )
            atualizacao["cancelado_em"] = (
                agora if atualizacao["status"] == "Cancelado" else None
            )
        if departamento_seguinte:
            atualizacao["sla_due_at"] = (
                agora + dt.timedelta(hours=departamento_seguinte.sla_horas)
                if departamento_seguinte.sla_horas is not None
                else None
            )
        if desassociar and "responsavel_user_id" in atualizacao:
            atualizacao["responsavel_nome"] = None
        for field, value in atualizacao.items():
            setattr(p, field, value)
        for event, details in historicos:
            _registrar_historico(db, p, _user, event, details)
        db.commit()

        partes_mensagem = []
        for evento, detalhes in historicos:
            if evento == "status_changed":
                partes_mensagem.append(
                    f"status {detalhes['de']} → {detalhes['para']}"
                )
            elif evento == "assigned":
                partes_mensagem.append(f"responsável atribuído: {detalhes['para']}")
            elif evento == "unassigned":
                partes_mensagem.append("responsável removido")
            elif evento == "description_updated":
                partes_mensagem.append("descrição atualizada")
            elif evento == "department_handoff":
                partes_mensagem.append(
                    f"encaminhado para {detalhes['setor_nome']}"
                )
        if partes_mensagem:
            background.add_task(manager.broadcast, {
                "tipo": (
                    "encaminhamento"
                    if departamento_seguinte
                    else "protocolo_atualizado"
                ),
                "mensagem": f"Protocolo {p.numero}: " + "; ".join(partes_mensagem),
                "protocolo": p.numero,
                "status": p.status,
                "departamento": p.departamento_chave,
                "departamentos": list(protocol_departments(p)),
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
    background: BackgroundTasks,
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
    usuarios_mencionaveis = {
        user.id: user for user in _usuarios_mencionaveis(db, p)
    }
    mencoes = [
        usuarios_mencionaveis[user_id]
        for user_id in body.mencoes_user_ids
        if user_id in usuarios_mencionaveis
    ]
    if len(mencoes) != len(body.mencoes_user_ids):
        raise HTTPException(400, "Uma ou mais menções não podem acessar este protocolo.")
    texto_comentario = comentario.casefold()
    if any(f"@{usuario.nome}".casefold() not in texto_comentario for usuario in mencoes):
        raise HTTPException(400, "O comentário precisa conter o nome de cada pessoa mencionada.")
    history = _registrar_historico(db, p, _user, "comment", comentario=comentario)
    db.flush()
    for usuario in mencoes:
        db.add(MentionNotification(
            recipient_user_id=usuario.id,
            history_id=history.id,
            created_at=history.created_at,
        ))
    db.commit()
    background.add_task(manager.broadcast, {
        "tipo": "comentario_interno",
        "mensagem": f"Novo comentário de {_user['nome']} no protocolo {p.numero}.",
        "protocolo": p.numero,
        "status": p.status,
        "departamentos": list(protocol_departments(p)),
        "criado_por_user_id": p.criado_por_user_id,
        "mencionados_user_ids": body.mencoes_user_ids,
        "ator_nome": _user["nome"],
        "timestamp": _agora(),
    })
    return history
