from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ...core.config import settings
from ...core.rbac import is_master
from ...core.security import require_permission
from ...core.workflow import create_approval_request
from ...db.database import get_db
from ...db.documents import utcnow
from ...db.models import Department, Holiday
from ...schemas import (
    AprovacaoOut,
    DepartamentoCreate,
    DepartamentoOut,
    DepartamentoUpdate,
    FeriadoIn,
    FeriadoOut,
)
from ...services.realtime import manager

router = APIRouter(prefix="/departamentos", tags=["Departamentos"])
_MASTER_ONLY_FIELDS = frozenset({"nome", "icone", "ramal", "email", "horario", "descricao", "ativo"})


@router.get("", response_model=list[DepartamentoOut])
def listar(
    incluir_inativos: bool = False,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("departamentos.read")),
):
    query = select(Department)
    if not (incluir_inativos and is_master(_user)):
        query = query.where(Department.ativo.is_(True))
    return list(db.scalars(query.order_by(Department.id)))


@router.post("", status_code=201, response_model=DepartamentoOut)
def criar(
    body: DepartamentoCreate,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("departamentos.update")),
):
    if not is_master(_user):
        raise HTTPException(403, "Somente usuários MASTER podem criar novos departamentos.")
    if db.scalar(select(Department.id).where(Department.chave == body.chave)):
        raise HTTPException(409, "Já existe um departamento com essa chave.")
    departamento = Department(
        chave=body.chave,
        nome=body.nome,
        icone=body.icone or "🏢",
        ramal=body.ramal,
        email=body.email,
        horario=body.horario,
        descricao=body.descricao,
        sla_horas=body.sla_horas,
        auto_atribuicao=body.auto_atribuicao,
        ativo=True,
    )
    db.add(departamento)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Já existe um departamento com essa chave.") from exc
    return departamento


@router.get("/feriados", response_model=list[FeriadoOut])
def listar_feriados(
    db=Depends(get_db),
    user: dict = Depends(require_permission("departamentos.read")),
):
    tenant = user.get("tenant_key") or "default"
    return list(db.scalars(
        select(Holiday)
        .where(Holiday.tenant_key == tenant, Holiday.ativo.is_(True))
        .order_by(Holiday.recorrente.desc(), Holiday.data.asc(), Holiday.id.asc())
    ))


@router.post("/feriados", status_code=201, response_model=FeriadoOut)
def criar_feriado(
    body: FeriadoIn,
    db=Depends(get_db),
    user: dict = Depends(require_permission("departamentos.update")),
):
    tenant = user.get("tenant_key") or "default"
    feriado = Holiday(
        tenant_key=tenant,
        data=body.data,
        nome=body.nome,
        tipo=body.tipo,
        recorrente=body.recorrente,
        ativo=True,
        criado_em=utcnow(),
    )
    db.add(feriado)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Já existe um feriado com esta data e nome.") from exc
    db.refresh(feriado)
    return feriado


@router.delete("/feriados/{feriado_id}")
def remover_feriado(
    feriado_id: int,
    db=Depends(get_db),
    user: dict = Depends(require_permission("departamentos.update")),
):
    tenant = user.get("tenant_key") or "default"
    feriado = db.scalar(
        select(Holiday).where(Holiday.id == feriado_id, Holiday.tenant_key == tenant)
    )
    if not feriado:
        raise HTTPException(404, "Feriado não encontrado.")
    db.delete(feriado)
    db.commit()
    return {"mensagem": "Feriado removido."}


@router.get("/{chave}", response_model=DepartamentoOut)
def buscar(
    chave: str,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("departamentos.read")),
):
    d = db.scalar(select(Department).where(Department.chave == chave))
    if not d:
        raise HTTPException(404, "Departamento não encontrado.")
    return d


@router.patch("/{chave}", response_model=DepartamentoOut)
def atualizar(
    chave: str,
    body: DepartamentoUpdate,
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("departamentos.update")),
):
    query = select(Department).where(Department.chave == chave)
    if not is_master(_user):
        query = query.where(Department.ativo.is_(True))
    departamento = db.scalar(query)
    if not departamento:
        raise HTTPException(404, "Departamento não encontrado.")

    campos = body.model_dump(exclude_unset=True)
    solicitar_aprovacao = campos.pop("solicitar_aprovacao", False)
    motivo = campos.pop("motivo", None)

    if (_MASTER_ONLY_FIELDS & campos.keys()) and not is_master(_user):
        raise HTTPException(
            403,
            "Somente usuários MASTER podem editar configurações cadastrais do departamento.",
        )
    if "nome" in campos and (campos["nome"] is None or not campos["nome"].strip()):
        raise HTTPException(400, "O nome do departamento não pode ficar vazio.")
    if "ativo" in campos and campos["ativo"] is None:
        raise HTTPException(400, "O campo ativo não pode ser nulo.")
    if "auto_atribuicao" in campos and campos["auto_atribuicao"] is None:
        raise HTTPException(400, "O campo auto_atribuicao não pode ser nulo.")

    if campos and (solicitar_aprovacao or settings.REQUIRE_APPROVAL_FOR_CONFIG_CHANGES):
        approval, ws_event = create_approval_request(
            db,
            acao="alterar_configuracao",
            payload=campos,
            solicitante_user=_user,
            solicitante_tipo="user",
            motivo=motivo or f"Alteração de configuração do setor {departamento.nome}.",
            departamento_chave=departamento.chave,
        )
        db.commit()
        background.add_task(manager.broadcast, ws_event)
        return JSONResponse(
            status_code=202,
            content={
                "executado": False,
                "mensagem": f"Alteração de configuração enviada para aprovação humana (#{approval.id}).",
                "aprovacao_pendente": AprovacaoOut.model_validate(approval).model_dump(mode="json"),
            },
        )

    if campos:
        for campo, valor in campos.items():
            setattr(departamento, campo, valor)
        db.commit()
    return departamento
