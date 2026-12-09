from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ...core.rbac import MASTER_ONLY_PERMISSIONS, PERMISSIONS, PERMISSION_CODES, is_master
from ...core.security import require_permission
from ...db.database import get_db
from ...db.documents import utcnow
from ...db.models import Department, Role
from ...schemas import PermissionOut, RoleIn, RoleOut

router = APIRouter(prefix="/roles", tags=["Roles"])


@router.get("", response_model=list[RoleOut], dependencies=[Depends(require_permission("roles.read"))])
def listar(db=Depends(get_db)):
    return list(db.scalars(
        select(Role).where(Role.ativo.is_(True)).order_by(Role.nome)
    ))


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
    if setor not in {"ti", "dev"} or not db.scalar(
        select(Department.id).where(
            Department.chave == setor, Department.ativo.is_(True)
        )
    ):
        raise HTTPException(403, "Somente os setores de TI e Dev podem criar roles.")
    if db.scalar(select(Role.id).where(Role.chave == body.chave)):
        raise HTTPException(409, "Já existe uma role com essa chave.")

    codigos_invalidos = sorted(set(body.permissoes) - PERMISSION_CODES)
    if codigos_invalidos:
        raise HTTPException(400, f"Permissões inválidas: {', '.join(codigos_invalidos)}.")
    if len(set(body.permissoes)) != len(body.permissoes):
        raise HTTPException(400, "A lista de permissões não pode conter duplicatas.")
    # Anti-escalonamento: quem não é MASTER não concede permissões exclusivas de MASTER
    # nem permissões que ele próprio não possui.
    if not is_master(user):
        proibidas = sorted(set(body.permissoes) & MASTER_ONLY_PERMISSIONS)
        if proibidas:
            raise HTTPException(
                403,
                f"Somente MASTER pode conceder as permissões: {', '.join(proibidas)}.",
            )
        nao_possuidas = sorted(set(body.permissoes) - set(user.get("permissoes") or []))
        if nao_possuidas:
            raise HTTPException(
                403,
                f"Você não pode conceder permissões que não possui: {', '.join(nao_possuidas)}.",
            )

    role = Role(
        chave=body.chave,
        nome=body.nome,
        descricao=body.descricao,
        permissoes=body.permissoes,
        ativo=True,
        sistema=False,
        criado_em=utcnow(),
    )
    db.add(role)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Já existe uma role com essa chave.") from exc
    return role
