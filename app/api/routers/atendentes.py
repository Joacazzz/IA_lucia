from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ...core.security import require_permission
from ...db.database import get_db
from ...db.models import Attendant, Department
from ...schemas import AtendenteIn, AtendenteOut

router = APIRouter(prefix="/atendentes", tags=["Atendentes"])


@router.get("", response_model=list[AtendenteOut])
def listar(
    departamento: Optional[str] = None,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("atendentes.read")),
):
    statement = select(Attendant).where(Attendant.ativo.is_(True))
    if departamento:
        statement = statement.where(Attendant.departamento_chave == departamento)
    return list(db.scalars(statement.order_by(Attendant.nome)))


@router.post("", status_code=201, response_model=AtendenteOut)
def criar(
    body: AtendenteIn,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("atendentes.create")),
):
    if db.scalar(select(Attendant.id).where(Attendant.email == body.email)):
        raise HTTPException(400, "E-mail já cadastrado.")
    if not db.scalar(select(Department.id).where(Department.chave == body.departamento_chave)):
        raise HTTPException(400, "Departamento inválido.")
    a = Attendant(
        nome=body.nome,
        email=body.email,
        departamento_chave=body.departamento_chave,
        ativo=True,
    )
    db.add(a)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(400, "E-mail já cadastrado.") from exc
    return a


@router.delete("/{id}")
def desativar(
    id: int,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("atendentes.delete")),
):
    a = db.get(Attendant, id)
    if not a:
        raise HTTPException(404, "Atendente não encontrado.")
    a.ativo = False
    db.commit()
    return {"mensagem": f"Atendente {a.nome} desativado."}
