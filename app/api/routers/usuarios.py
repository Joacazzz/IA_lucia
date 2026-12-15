from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy import select

from ...core.security import require_any_permission, resolve_user
from ...db.database import get_db
from ...db.models import User
from ...schemas import UsuarioAprovarIn, UsuarioIn, UsuarioOut, UsuarioResetSenhaIn, UsuarioUpdate
from ...services.realtime_service import manager
from ...services.user_service import UserService

router = APIRouter(prefix="/usuarios", tags=["Usuários"])


@router.get(
    "",
    response_model=list[UsuarioOut],
)
def listar(
    db=Depends(get_db),
    current_user: dict = Depends(
        require_any_permission("usuarios.read", "users:manage_ops", "users:manage_all")
    ),
):
    tenant = current_user.get("tenant_key") or "default"
    return [
        resolve_user(user, db)
        for user in db.scalars(
            select(User).where(User.tenant_key == tenant).order_by(User.id)
        )
    ]


@router.post(
    "",
    status_code=201,
    response_model=UsuarioOut,
)
def criar(
    body: UsuarioIn,
    db=Depends(get_db),
    current_user: dict = Depends(
        require_any_permission("usuarios.create", "users:manage_ops", "users:manage_all")
    ),
):
    return UserService.create_user(db, current_user, body)


@router.patch("/{user_id}", response_model=UsuarioOut)
def atualizar(
    user_id: int,
    body: UsuarioUpdate,
    background: BackgroundTasks,
    db=Depends(get_db),
    current_user: dict = Depends(
        require_any_permission("usuarios.update", "users:manage_ops", "users:manage_all")
    ),
):
    resolved, auth_changed = UserService.update_user(db, current_user, user_id, body)
    if auth_changed:
        background.add_task(manager.disconnect_user, user_id)
    return resolved


@router.post("/{user_id}/aprovar", response_model=UsuarioOut)
def aprovar(
    user_id: int,
    body: UsuarioAprovarIn,
    db=Depends(get_db),
    current_user: dict = Depends(
        require_any_permission("usuarios.update", "users:manage_ops", "users:manage_all")
    ),
):
    return UserService.approve_user(
        db,
        current_user,
        user_id,
        departamento_chave=body.departamento_chave,
        papel=body.papel,
    )


@router.post("/{user_id}/reset-senha")
def resetar_senha(
    user_id: int,
    body: UsuarioResetSenhaIn,
    background: BackgroundTasks,
    db=Depends(get_db),
    current_user: dict = Depends(
        require_any_permission("usuarios.update", "users:manage_ops", "users:manage_all")
    ),
):
    user = UserService.reset_password(db, current_user, user_id, body.senha_nova)
    background.add_task(manager.disconnect_user, user.id)
    return {"mensagem": "Senha redefinida; o usuário precisará entrar novamente."}


@router.delete("/{user_id}")
def excluir(
    user_id: int,
    background: BackgroundTasks,
    db=Depends(get_db),
    current_user: dict = Depends(
        require_any_permission("usuarios.update", "users:manage_ops", "users:manage_all")
    ),
):
    deleted_id = UserService.delete_user(db, current_user, user_id)
    background.add_task(manager.disconnect_user, deleted_id)
    return {"mensagem": "Usuário removido."}
