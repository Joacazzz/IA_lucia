from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from ...core.security import hash_password, require_permission, resolve_user
from ...db.database import get_db
from ...db.documents import utcnow
from ...db.models import Department, Protocol, ProtocolHistory, Role, User
from ...schemas import UsuarioIn, UsuarioOut, UsuarioResetSenhaIn, UsuarioUpdate
from ...services.realtime import manager

router = APIRouter(prefix="/usuarios", tags=["Usuários"])


@router.get(
    "",
    response_model=list[UsuarioOut],
    dependencies=[Depends(require_permission("usuarios.read"))],
)
def listar(
    db=Depends(get_db),
):
    return [
        resolve_user(user, db)
        for user in db.scalars(select(User).order_by(User.id))
    ]


@router.post(
    "",
    status_code=201,
    response_model=UsuarioOut,
    dependencies=[Depends(require_permission("usuarios.create"))],
)
def criar(
    body: UsuarioIn,
    db=Depends(get_db),
):
    if db.scalar(select(User.id).where(User.email == body.email)):
        raise HTTPException(400, "E-mail já cadastrado.")
    if body.cpf and db.scalar(select(User.id).where(User.cpf == body.cpf)):
        raise HTTPException(400, "CPF já cadastrado.")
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
        sobrenome=body.sobrenome,
        email=body.email,
        telefone=body.telefone,
        cpf=body.cpf,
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
        raise HTTPException(400, "E-mail ou CPF já cadastrado.") from exc
    return resolve_user(u, db)


@router.patch("/{user_id}", response_model=UsuarioOut)
def atualizar(
    user_id: int,
    body: UsuarioUpdate,
    background: BackgroundTasks,
    db=Depends(get_db),
    current_user: dict = Depends(require_permission("usuarios.update")),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "Usuário não encontrado.")

    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(400, "Informe ao menos um campo para atualizar.")
    for field in ("nome", "email", "papel", "ativo"):
        if field in fields and fields[field] is None:
            raise HTTPException(400, f"O campo {field} não pode ser nulo.")
    if "nome" in fields:
        fields["nome"] = fields["nome"].strip()
        if not fields["nome"]:
            raise HTTPException(400, "O nome não pode ficar vazio.")
    if "departamento_chave" in fields and fields["departamento_chave"] is not None:
        fields["departamento_chave"] = fields["departamento_chave"].strip() or None
    if fields.get("ativo") is False and user.id == current_user["id"]:
        raise HTTPException(400, "Não é possível desativar a própria conta.")

    if "email" in fields and db.scalar(
        select(User.id).where(User.email == fields["email"], User.id != user_id)
    ):
        raise HTTPException(400, "E-mail já cadastrado.")
    if fields.get("cpf") and db.scalar(
        select(User.id).where(User.cpf == fields["cpf"], User.id != user_id)
    ):
        raise HTTPException(400, "CPF já cadastrado.")
    if "papel" in fields and not db.scalar(
        select(Role.id).where(Role.chave == fields["papel"], Role.ativo.is_(True))
    ):
        raise HTTPException(400, "Role inválida ou inativa.")
    if fields.get("departamento_chave") and not db.scalar(
        select(Department.id).where(
            Department.chave == fields["departamento_chave"],
            Department.ativo.is_(True),
        )
    ):
        raise HTTPException(400, "Setor inválido ou inativo.")

    changed = {
        field: value
        for field, value in fields.items()
        if getattr(user, field) != value
    }
    if not changed:
        return resolve_user(user, db)

    auth_changed = bool({"email", "papel", "departamento_chave", "ativo"} & changed.keys())
    old_name = user.nome
    old_department = user.departamento_chave
    for field, value in changed.items():
        setattr(user, field, value)
    if auth_changed:
        user.auth_version += 1

    if "nome" in changed:
        db.execute(
            update(Protocol)
            .where(Protocol.responsavel_user_id == user.id)
            .values(responsavel_nome=user.nome)
        )

    department_changed = (
        "departamento_chave" in changed
        and user.departamento_chave != old_department
    )
    deactivated = changed.get("ativo") is False
    if deactivated or department_changed:
        conditions = [
            Protocol.responsavel_user_id == user.id,
            Protocol.status.not_in(["Resolvido", "Cancelado"]),
        ]
        if department_changed and not deactivated:
            conditions.append(Protocol.departamento_chave != user.departamento_chave)
        protocolos = list(db.scalars(select(Protocol).where(*conditions)))
        reason = "usuário desativado" if deactivated else "mudança de setor"
        for protocol in protocolos:
            previous_name = protocol.responsavel_nome or old_name
            protocol.responsavel_user_id = None
            protocol.responsavel_nome = None
            db.add(ProtocolHistory(
                protocol_id=protocol.id,
                numero=protocol.numero,
                event="unassigned",
                details={"de": previous_name, "motivo": reason},
                actor_id=current_user["id"],
                actor_nome=current_user["nome"],
                actor_role=current_user["papel"],
                created_at=utcnow(),
            ))

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(400, "E-mail ou CPF já cadastrado.") from exc

    if auth_changed:
        background.add_task(manager.disconnect_user, user.id)
    return resolve_user(user, db)


@router.post(
    "/{user_id}/reset-senha",
    dependencies=[Depends(require_permission("usuarios.update"))],
)
def resetar_senha(
    user_id: int,
    body: UsuarioResetSenhaIn,
    background: BackgroundTasks,
    db=Depends(get_db),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "Usuário não encontrado.")
    user.senha_hash = hash_password(body.senha_nova)
    user.auth_version += 1
    db.commit()
    background.add_task(manager.disconnect_user, user.id)
    return {"mensagem": "Senha redefinida; o usuário precisará entrar novamente."}
