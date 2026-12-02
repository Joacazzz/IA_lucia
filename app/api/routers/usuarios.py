from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ...core.security import hash_password, require_permission, resolve_user
from ...db.database import get_db
from ...db.documents import utcnow
from ...db.models import Department, Role, User
from ...schemas import UsuarioIn, UsuarioOut

router = APIRouter(prefix="/usuarios", tags=["Usuários"])


@router.get("", response_model=list[UsuarioOut])
def listar(
    db=Depends(get_db),
    _user: dict = Depends(require_permission("usuarios.read")),
):
    return [
        resolve_user(user, db)
        for user in db.scalars(
            select(User).where(User.ativo.is_(True)).order_by(User.id)
        )
    ]


@router.post("", status_code=201, response_model=UsuarioOut)
def criar(
    body: UsuarioIn,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("usuarios.create")),
):
    if db.scalar(select(User.id).where(User.email == body.email)):
        raise HTTPException(400, "E-mail já cadastrado.")
    if not db.scalar(
        select(Role.id).where(Role.chave == body.papel, Role.ativo.is_(True))
    ):
        raise HTTPException(400, "Role inválida ou inativa.")
    setor = body.departamento_chave or None
    if setor and not db.scalar(
        select(Department.id).where(
            Department.chave == setor, Department.ativo.is_(True)
        )
    ):
        raise HTTPException(400, "Setor inválido ou inativo.")
    u = User(
        nome=body.nome,
        email=body.email,
        senha_hash=hash_password(body.senha),
        papel=body.papel,
        departamento_chave=setor,
        ativo=True,
        criado_em=utcnow(),
    )
    db.add(u)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(400, "E-mail já cadastrado.") from exc
    return resolve_user(u, db)
