from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import select

from ...core.config import settings
from ...core.rbac import is_master
from ...core.security import require_permission
from ...core.workflow import create_approval_request
from ...db.database import get_db
from ...db.models import Department
from ...schemas import AprovacaoOut, DepartamentoOut, DepartamentoUpdate
from ...services.realtime import manager

router = APIRouter(prefix="/departamentos", tags=["Departamentos"])
_MASTER_ONLY_FIELDS = frozenset({"ramal", "email", "horario", "descricao"})


@router.get("", response_model=list[DepartamentoOut])
def listar(db=Depends(get_db), _user: dict = Depends(require_permission("departamentos.read"))):
    return list(db.scalars(
        select(Department).where(Department.ativo.is_(True)).order_by(Department.id)
    ))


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
    departamento = db.scalar(
        select(Department).where(
            Department.chave == chave, Department.ativo.is_(True)
        )
    )
    if not departamento:
        raise HTTPException(404, "Departamento não encontrado.")
    campos = body.model_dump(exclude_unset=True)
    solicitar_aprovacao = campos.pop("solicitar_aprovacao", False)
    motivo = campos.pop("motivo", None)

    if (_MASTER_ONLY_FIELDS & campos.keys()) and not is_master(_user):
        raise HTTPException(
            403,
            "Somente usuários MASTER podem editar ramal, e-mail, horário ou descrição do departamento.",
        )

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
