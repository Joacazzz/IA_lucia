"""Camada de serviço de usuários com travas de governança (Último MASTER e Teto do ADMIN)."""
from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from ..core.rbac import (
    ADMIN_MANAGEABLE_ROLES,
    ELEVATED_ROLES,
    PRIVILEGED_ADMIN_ONLY_PERMISSIONS,
)
from ..core.security import hash_password, resolve_user
from ..db.documents import utcnow
from ..db.models import Department, Protocol, ProtocolHistory, Role, User
from ..schemas import UsuarioIn, UsuarioUpdate

LAST_MASTER_MESSAGE = "Não é possível remover ou rebaixar o último MASTER ativo"


class UserService:
    """Regras de domínio obrigatórias para criação, edição, rebaixamento e exclusão de usuários."""

    @staticmethod
    def _get_target_in_tenant(db, actor: dict, user_id: int) -> User:
        """Busca o usuário-alvo restrito ao tenant do ator (anti-IDOR entre tenants)."""
        user = db.scalar(
            select(User).where(
                User.id == user_id,
                User.tenant_key == (actor.get("tenant_key") or "default"),
            )
        )
        if not user:
            raise HTTPException(404, "Usuário não encontrado.")
        return user

    @staticmethod
    def _actor_can_manage_all(actor: dict) -> bool:
        return (
            actor.get("papel") == "master"
            and "users:manage_all" in set(actor.get("permissoes") or [])
        )

    @staticmethod
    def _ensure_not_last_active_master(db, target_user: User) -> None:
        if target_user.papel != "master" or not target_user.ativo:
            return
        active_masters = db.scalar(
            select(func.count())
            .select_from(User)
            .where(User.papel == "master", User.ativo.is_(True))
        )
        if (active_masters or 0) <= 1:
            raise HTTPException(409, LAST_MASTER_MESSAGE)

    @classmethod
    def _enforce_admin_ceiling(
        cls,
        db,
        actor: dict,
        *,
        target_role: str | None = None,
        existing_target: User | None = None,
    ) -> None:
        if cls._actor_can_manage_all(actor):
            return

        if existing_target is not None:
            if existing_target.papel in ELEVATED_ROLES:
                raise HTTPException(
                    403,
                    "Teto de promoção do ADMIN: você não pode alterar, desativar ou remover contas ADMIN ou MASTER.",
                )
            existing_role = db.scalar(select(Role).where(Role.chave == existing_target.papel))
            if existing_role and (set(existing_role.permissoes or []) & PRIVILEGED_ADMIN_ONLY_PERMISSIONS):
                raise HTTPException(
                    403,
                    "Teto de promoção do ADMIN: esta conta possui permissões administrativas protegidas.",
                )

        if target_role is not None:
            if target_role in ELEVATED_ROLES or target_role not in ADMIN_MANAGEABLE_ROLES:
                raise HTTPException(
                    403,
                    "Teto de promoção do ADMIN: um ADMIN só pode criar ou promover contas para USER ou OPERATOR.",
                )

    @classmethod
    def create_user(cls, db, actor: dict, body: UsuarioIn) -> dict:
        cls._enforce_admin_ceiling(db, actor, target_role=body.papel)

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
            tenant_key=actor.get("tenant_key") or "default",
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

    @classmethod
    def update_user(
        cls,
        db,
        actor: dict,
        user_id: int,
        body: UsuarioUpdate,
    ) -> tuple[dict, bool]:
        user = cls._get_target_in_tenant(db, actor, user_id)

        fields = body.model_dump(exclude_unset=True)
        if not fields:
            raise HTTPException(400, "Informe ao menos um campo para atualizar.")
        for field in ("nome", "email", "papel", "ativo", "status_presenca"):
            if field in fields and fields[field] is None:
                raise HTTPException(400, f"O campo {field} não pode ser nulo.")
        if "nome" in fields:
            fields["nome"] = fields["nome"].strip()
            if not fields["nome"]:
                raise HTTPException(400, "O nome não pode ficar vazio.")
        if "departamento_chave" in fields and fields["departamento_chave"] is not None:
            fields["departamento_chave"] = fields["departamento_chave"].strip() or None

        # Trava 2: Teto de Promoção do ADMIN (checa alvo existente e role desejada)
        cls._enforce_admin_ceiling(
            db,
            actor,
            target_role=fields.get("papel"),
            existing_target=user,
        )

        # Trava 1: Proteção do Último MASTER (antes de desativar ou rebaixar)
        deactivating = fields.get("ativo") is False and user.ativo
        demoting_master = (
            "papel" in fields
            and user.papel == "master"
            and fields["papel"] != "master"
        )
        if deactivating or demoting_master:
            cls._ensure_not_last_active_master(db, user)

        if fields.get("ativo") is False and user.id == actor["id"]:
            raise HTTPException(400, "Não é possível desativar a própria conta.")

        effective_dept = (
            fields["departamento_chave"]
            if "departamento_chave" in fields
            else user.departamento_chave
        )
        if user.pendente_aprovacao and fields.get("ativo") is True and not effective_dept:
            raise HTTPException(
                400,
                "Defina um setor antes de aprovar uma conta pendente.",
            )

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
            return resolve_user(user, db), False

        auth_changed = bool({"email", "papel", "departamento_chave", "ativo"} & changed.keys())
        old_name = user.nome
        old_department = user.departamento_chave
        for field, value in changed.items():
            setattr(user, field, value)
        if user.pendente_aprovacao and user.ativo:
            user.pendente_aprovacao = False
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
                    actor_id=actor["id"],
                    actor_nome=actor["nome"],
                    actor_role=actor["papel"],
                    trigger_type="user",
                    trigger_source=f"user:{actor.get('email', actor['id'])}",
                    created_at=utcnow(),
                ))

        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(400, "E-mail ou CPF já cadastrado.") from exc

        return resolve_user(user, db), auth_changed

    @classmethod
    def approve_user(
        cls,
        db,
        actor: dict,
        user_id: int,
        *,
        departamento_chave: str,
        papel: str | None = None,
    ) -> dict:
        """Aprova um cadastro pendente, definindo obrigatoriamente o setor (e opcionalmente a role)."""
        user = cls._get_target_in_tenant(db, actor, user_id)
        if not user.pendente_aprovacao and user.ativo:
            raise HTTPException(409, "Esta conta já está aprovada e ativa.")

        dept_key = (departamento_chave or "").strip()
        if not dept_key or not db.scalar(
            select(Department.id).where(
                Department.chave == dept_key,
                Department.ativo.is_(True),
            )
        ):
            raise HTTPException(400, "Selecione um setor válido e ativo para aprovar o cadastro.")

        target_role = (papel or "").strip() or user.papel
        cls._enforce_admin_ceiling(
            db,
            actor,
            target_role=target_role,
            existing_target=user,
        )
        if not db.scalar(
            select(Role.id).where(Role.chave == target_role, Role.ativo.is_(True))
        ):
            raise HTTPException(400, "Role inválida ou inativa.")

        user.departamento_chave = dept_key
        user.papel = target_role
        user.ativo = True
        user.pendente_aprovacao = False
        user.auth_version += 1
        db.commit()
        return resolve_user(user, db)

    @classmethod
    def reset_password(cls, db, actor: dict, user_id: int, senha_nova: str) -> User:
        user = cls._get_target_in_tenant(db, actor, user_id)
        cls._enforce_admin_ceiling(db, actor, existing_target=user)
        user.senha_hash = hash_password(senha_nova)
        user.auth_version += 1
        db.commit()
        return user

    @classmethod
    def delete_user(cls, db, actor: dict, user_id: int) -> int:
        user = cls._get_target_in_tenant(db, actor, user_id)
        cls._enforce_admin_ceiling(db, actor, existing_target=user)
        cls._ensure_not_last_active_master(db, user)
        if user.id == actor["id"]:
            raise HTTPException(400, "Não é possível excluir a própria conta.")
        deleted_id = user.id
        db.delete(user)
        db.commit()
        return deleted_id
