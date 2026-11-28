from fastapi import APIRouter, Depends, HTTPException
from pymongo.errors import DuplicateKeyError

from ...core.rbac import PERMISSIONS, PERMISSION_CODES
from ...core.security import require_permission
from ...db.database import get_db
from ...db.documents import next_id, utcnow
from ...schemas import PermissionOut, RoleIn, RoleOut

router = APIRouter(prefix="/roles", tags=["Roles"])


@router.get("", response_model=list[RoleOut], dependencies=[Depends(require_permission("roles.read"))])
def listar(db=Depends(get_db)):
    return list(db.roles.find({"ativo": True}, {"_id": 0}).sort("nome", 1))


@router.get(
    "/permissoes",
    response_model=list[PermissionOut],
    dependencies=[Depends(require_permission("roles.read"))],
)
def listar_permissoes():
    return list(PERMISSIONS)


@router.post("", status_code=201, response_model=RoleOut)
def criar(
    body: RoleIn,
    user: dict = Depends(require_permission("roles.create")),
    db=Depends(get_db),
):
    setor = user.get("departamento_chave")
    if setor not in {"ti", "dev"} or not db.departamentos.find_one(
        {"chave": setor, "ativo": True}, {"_id": 1}
    ):
        raise HTTPException(403, "Somente os setores de TI e Dev podem criar roles.")
    if db.roles.find_one({"chave": body.chave}, {"_id": 1}):
        raise HTTPException(409, "Já existe uma role com essa chave.")

    codigos_invalidos = sorted(set(body.permissoes) - PERMISSION_CODES)
    if codigos_invalidos:
        raise HTTPException(400, f"Permissões inválidas: {', '.join(codigos_invalidos)}.")
    if len(set(body.permissoes)) != len(body.permissoes):
        raise HTTPException(400, "A lista de permissões não pode conter duplicatas.")

    role = {
        "id": next_id("roles"),
        "chave": body.chave,
        "nome": body.nome,
        "descricao": body.descricao,
        "permissoes": body.permissoes,
        "ativo": True,
        "sistema": False,
        "criado_em": utcnow(),
    }
    try:
        db.roles.insert_one(role)
    except DuplicateKeyError as exc:
        raise HTTPException(409, "Já existe uma role com essa chave.") from exc
    role.pop("_id", None)
    return role
