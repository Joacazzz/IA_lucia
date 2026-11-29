import datetime as dt
import re
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response

from ...core.access import protocol_filter
from ...core.config import settings
from ...core.security import require_permission
from ...db.database import get_db
from ...db.documents import next_id, utcnow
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
    protocolo: dict,
    usuario: dict,
    event: str,
    details: dict | None = None,
    comentario: str | None = None,
) -> None:
    db.protocolo_historico.insert_one({
        "id": next_id("protocolo_historico"),
        "protocol_id": protocolo["id"],
        "numero": protocolo["numero"],
        "event": event,
        "details": details or {},
        "comentario": comentario,
        "actor_id": usuario["id"],
        "actor_nome": usuario["nome"],
        "actor_role": usuario["papel"],
        "created_at": utcnow(),
    })


@router.get("", response_model=list[ProtocoloOut])
def listar(
    response: Response,
    departamento: Optional[str] = None,
    status: Optional[Status] = None,
    meus: bool = False,
    q: Optional[str] = Query(None, max_length=100, description="Busca por nome do solicitante ou número"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db=Depends(get_db),
    _user: dict = Depends(require_permission("protocolos.read")),
):
    filtro = {}
    if departamento:
        filtro["departamento_chave"] = departamento
    if status:
        filtro["status"] = status
    if q:
        termo = re.escape(q.strip())
        filtro["$or"] = [
            {"nome_solicitante": {"$regex": termo, "$options": "i"}},
            {"numero": {"$regex": termo, "$options": "i"}},
        ]
    filtro = protocol_filter(_user, filtro)
    if meus:
        atendente = db.atendentes.find_one(
            {
                "email": {
                    "$regex": f"^{re.escape(_user['email'])}$",
                    "$options": "i",
                },
                "ativo": True,
            },
            {"id": 1},
        )
        if atendente:
            filtro["assigned_atendente_id"] = atendente["id"]
        else:
            filtro["id"] = {"$in": []}
    response.headers["X-Total-Count"] = str(db.protocolos.count_documents(filtro))
    return list(
        db.protocolos.find(filtro)
        .sort([("criado_em", -1), ("id", -1)])
        .skip(offset)
        .limit(limit)
    )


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
    return list(
        db.atendentes.find(
            {"ativo": True, "departamento_chave": departamento}
        ).sort("nome", 1)
    )


@router.get("/{numero}", response_model=ProtocoloOut)
def buscar(
    numero: str,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("protocolos.read")),
):
    p = db.protocolos.find_one(protocol_filter(_user, {"numero": numero}))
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
    if _user.get("papel") != "admin" and (
        not _user.get("departamento_chave")
        or body.departamento_chave != _user["departamento_chave"]
    ):
        raise HTTPException(403, "Você só pode criar protocolos do seu setor.")
    depto = db.departamentos.find_one({"chave": body.departamento_chave})
    if not depto:
        raise HTTPException(400, "Departamento inválido.")

    agora = utcnow()
    protocolo_id = next_id("protocolos")
    numero = f"{dt.datetime.now(_TZ):%Y%m%d}-{protocolo_id:04d}"
    p = {
        "id": protocolo_id,
        "numero": numero,
        "departamento_chave": body.departamento_chave,
        "nome_solicitante": body.nome_solicitante,
        "contato": body.contato,
        "descricao": body.descricao,
        "status": "Aberto",
        "criado_em": agora,
        "atualizado_em": agora,
    }
    if depto.get("sla_horas") is not None:
        p["sla_horas"] = depto["sla_horas"]
        p["sla_due_at"] = agora + dt.timedelta(hours=depto["sla_horas"])
    db.protocolos.insert_one(p)
    _registrar_historico(
        db,
        p,
        _user,
        "created",
        {"status": "Aberto"},
    )

    background.add_task(manager.broadcast, {
        "tipo": "novo_protocolo",
        "mensagem": f"Novo protocolo {p['numero']} — {depto['nome']}",
        "protocolo": p["numero"],
        "departamento": p["departamento_chave"],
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
    p = db.protocolos.find_one(protocol_filter(_user, {"numero": numero}))
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
    campos = body.model_dump(exclude_unset=True)
    atualizacao = {}
    historicos = []
    if campos.get("status") and campos["status"] != p["status"]:
        atualizacao["status"] = campos["status"]
        historicos.append((
            "status_changed",
            {"de": p["status"], "para": campos["status"]},
        ))
        if campos["status"] == "Resolvido":
            atualizacao["resolvido_em"] = utcnow()
        else:
            atualizacao["resolvido_em"] = None
        if campos["status"] == "Cancelado":
            atualizacao["cancelado_em"] = utcnow()
        elif p["status"] == "Cancelado":
            atualizacao["cancelado_em"] = None
    if campos.get("descricao") and campos["descricao"] != p.get("descricao"):
        atualizacao["descricao"] = campos["descricao"]
        historicos.append(("description_updated", {}))

    desassociar = (
        "assigned_atendente_id" in campos
        and campos["assigned_atendente_id"] is None
    )
    if "assigned_atendente_id" in campos and not desassociar:
        atendente = db.atendentes.find_one({
            "id": campos["assigned_atendente_id"],
            "ativo": True,
            "departamento_chave": p["departamento_chave"],
        })
        if not atendente:
            raise HTTPException(400, "Atendente inválido, inativo ou de outro setor.")
        if atendente["id"] != p.get("assigned_atendente_id"):
            atualizacao["assigned_atendente_id"] = atendente["id"]
            atualizacao["assigned_atendente_nome"] = atendente["nome"]
            historicos.append((
                "assigned",
                {
                    "de": p.get("assigned_atendente_nome"),
                    "para": atendente["nome"],
                },
            ))
    elif desassociar:
        if p.get("assigned_atendente_id") is not None:
            atualizacao["assigned_atendente_id"] = None
            historicos.append((
                "unassigned",
                {"de": p.get("assigned_atendente_nome")},
            ))

    if atualizacao:
        agora = utcnow()
        atualizacao["atualizado_em"] = agora
        if atualizacao.get("resolvido_em") is None:
            atualizacao.pop("resolvido_em", None)
        if atualizacao.get("cancelado_em") is None:
            atualizacao.pop("cancelado_em", None)
        update = {"$set": atualizacao}
        unset = {}
        if desassociar and "assigned_atendente_id" in atualizacao:
            unset["assigned_atendente_nome"] = ""
        if campos.get("status") and campos["status"] != "Resolvido":
            unset["resolvido_em"] = ""
        if campos.get("status") and campos["status"] != "Cancelado":
            unset["cancelado_em"] = ""
        if unset:
            update["$unset"] = unset
        db.protocolos.update_one({"id": p["id"]}, update)
        p.update(atualizacao)
        for field in unset:
            p.pop(field, None)
        for event, details in historicos:
            _registrar_historico(db, p, _user, event, details)

    background.add_task(manager.broadcast, {
        "tipo": "protocolo_atualizado",
        "mensagem": f"Protocolo {p['numero']} atualizado",
        "protocolo": p["numero"],
        "status": p["status"],
        "departamento": p["departamento_chave"],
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
    p = db.protocolos.find_one(protocol_filter(_user, {"numero": numero}))
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
    return list(
        db.protocolo_historico.find(
            {"protocol_id": p["id"]},
            {"_id": 0},
        )
        .sort([("created_at", -1), ("id", -1)])
        .skip(offset)
        .limit(limit)
    )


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
    p = db.protocolos.find_one(protocol_filter(_user, {"numero": numero}))
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
    comentario = body.comentario.strip()
    if not comentario:
        raise HTTPException(422, "O comentário não pode estar vazio.")
    _registrar_historico(db, p, _user, "comment", comentario=comentario)
    return db.protocolo_historico.find_one(
        {"protocol_id": p["id"], "event": "comment", "actor_id": _user["id"]},
        {"_id": 0},
        sort=[("created_at", -1), ("id", -1)],
    )
