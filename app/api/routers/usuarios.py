from fastapi import APIRouter, Depends, HTTPException

from ...core.security import hash_password, require_permission, resolve_user
from ...db.database import get_db
from ...db.documents import next_id, utcnow
from ...schemas import UsuarioIn, UsuarioOut

router = APIRouter(prefix="/usuarios", tags=["Usuários"])


@router.get("", response_model=list[UsuarioOut])
def listar(
    db=Depends(get_db),
    _user: dict = Depends(require_permission("usuarios.read")),
):
    return [
        resolve_user(user, db)
        for user in db.usuarios.find({"ativo": True}).sort("id", 1)
    ]


@router.post("", status_code=201, response_model=UsuarioOut)
def criar(
    body: UsuarioIn,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("usuarios.create")),
):
    if db.usuarios.find_one({"email": body.email}, {"_id": 1}):
        raise HTTPException(400, "E-mail já cadastrado.")
    if not db.roles.find_one({"chave": body.papel, "ativo": True}, {"_id": 1}):
        raise HTTPException(400, "Role inválida ou inativa.")
    setor = body.departamento_chave or None
    if setor and not db.departamentos.find_one(
        {"chave": setor, "ativo": True}, {"_id": 1}
    ):
        raise HTTPException(400, "Setor inválido ou inativo.")
    u = {
        "id": next_id("usuarios"),
        "nome": body.nome,
        "email": body.email,
        "senha_hash": hash_password(body.senha),
        "papel": body.papel,
        "departamento_chave": setor,
        "ativo": True,
        "criado_em": utcnow(),
    }
    db.usuarios.insert_one(u)
    return resolve_user(u, db)
