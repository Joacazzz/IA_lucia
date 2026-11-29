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
from ...schemas import AtendenteOut, ProtoCreate, ProtocoloOut, ProtoUpdate, Status
from ...services.realtime import manager

router = APIRouter(prefix="/protocolos", tags=["Protocolos"])
_TZ = ZoneInfo(settings.TIMEZONE)


def _agora() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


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
    db.protocolos.insert_one(p)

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
    if campos.get("status"):
        atualizacao["status"] = campos["status"]
    if campos.get("descricao"):
        atualizacao["descricao"] = campos["descricao"]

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
        atualizacao["assigned_atendente_id"] = atendente["id"]
        atualizacao["assigned_atendente_nome"] = atendente["nome"]
    elif desassociar:
        atualizacao["assigned_atendente_id"] = None

    if atualizacao:
        atualizacao["atualizado_em"] = utcnow()
        update = {"$set": atualizacao}
        if desassociar:
            update["$unset"] = {"assigned_atendente_nome": ""}
        db.protocolos.update_one({"id": p["id"]}, update)
        p.update(atualizacao)
        if desassociar:
            p.pop("assigned_atendente_nome", None)

    background.add_task(manager.broadcast, {
        "tipo": "status_atualizado",
        "mensagem": f"Protocolo {p['numero']} → {p['status']}",
        "protocolo": p["numero"],
        "status": p["status"],
        "departamento": p["departamento_chave"],
        "timestamp": _agora(),
    })
    return p


@router.delete("/{numero}")
def deletar(
    numero: str,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("protocolos.delete")),
):
    p = db.protocolos.find_one(protocol_filter(_user, {"numero": numero}))
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
    db.audit_logs.insert_one({
        "entity": "protocolo",
        "entity_id": p["id"],
        "protocol_number": p["numero"],
        "action": "deleted",
        "actor_id": _user["id"],
        "actor_role": _user["papel"],
        "created_at": utcnow(),
    })
    db.protocolos.delete_one({"id": p["id"]})
    return {"mensagem": f"Protocolo {numero} removido."}
