from fastapi import APIRouter, Depends, HTTPException

from ...core.security import require_permission
from ...db.database import get_db
from ...schemas import DepartamentoOut, DepartamentoUpdate

router = APIRouter(prefix="/departamentos", tags=["Departamentos"])


@router.get("", response_model=list[DepartamentoOut])
def listar(db=Depends(get_db), _user: dict = Depends(require_permission("departamentos.read"))):
    return list(db.departamentos.find({"ativo": True}).sort("id", 1))


@router.get("/{chave}", response_model=DepartamentoOut)
def buscar(
    chave: str,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("departamentos.read")),
):
    d = db.departamentos.find_one({"chave": chave})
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
    departamento = db.departamentos.find_one({"chave": chave, "ativo": True})
    if not departamento:
        raise HTTPException(404, "Departamento não encontrado.")
    campos = body.model_dump(exclude_unset=True)
    if campos:
        db.departamentos.update_one({"chave": chave}, {"$set": campos})
        departamento.update(campos)
    return departamento
