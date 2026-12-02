from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from ...core.security import require_permission
from ...db.database import get_db
from ...db.models import Department
from ...schemas import DepartamentoOut, DepartamentoUpdate

router = APIRouter(prefix="/departamentos", tags=["Departamentos"])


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
    if campos:
        for campo, valor in campos.items():
            setattr(departamento, campo, valor)
        db.commit()
    return departamento
