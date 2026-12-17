import datetime as dt
import hashlib
import logging
import math

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError

from ...core.rbac import get_lowest_permission_role
from ...core.security import (
    WS_TICKET_TTL_SECONDS,
    consume_password_reset_token,
    create_token,
    ensure_human_user,
    get_current_user,
    hash_password,
    issue_password_reset_token,
    issue_ws_ticket,
    resolve_user,
    require_permission,
    verify_password,
)
from ...db.database import get_db
from ...core.time import utcnow
from ...db.models import LoginAttempt, PasswordResetToken, Protocol, Role, User
from ...schemas import (
    CadastroIn,
    CadastroOut,
    ForgotPasswordIn,
    LoginIn,
    PerfilUpdateIn,
    ResetPasswordIn,
    TrocarSenhaIn,
    UsuarioOut,
    WSTicketOut,
)
from ...services.email_service import send_password_reset_email
from ...services.realtime_service import manager

router = APIRouter(prefix="/auth", tags=["Auth"])
log = logging.getLogger("lucia.auth")
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_MAX_ATTEMPTS = 5
# Limite por conta (independente do IP): mitiga força bruta distribuída / IP rotativo.
LOGIN_MAX_ATTEMPTS_PER_ACCOUNT = 20
CADASTRO_MAX_ATTEMPTS_PER_IP = 10
FORGOT_PASSWORD_MAX_ATTEMPTS_PER_IP = 10
FORGOT_PASSWORD_MAX_ATTEMPTS_PER_EMAIL = 5
RESET_PASSWORD_MAX_ATTEMPTS_PER_IP = 10
FORGOT_PASSWORD_GENERIC_MESSAGE = (
    "Se o e-mail estiver cadastrado e ativo, você receberá as instruções para redefinir sua senha."
)
# Hash fictício para igualar o tempo de resposta quando o e-mail não existe
# (evita enumeração de usuários por timing attack).
_DUMMY_PASSWORD_HASH = hash_password("lucia-dummy-password-timing-guard")


def _login_bucket(email: str, client_ip: str, now: dt.datetime) -> tuple[str, dt.datetime]:
    window_start = math.floor(now.timestamp() / LOGIN_WINDOW_SECONDS) * LOGIN_WINDOW_SECONDS
    window_end = dt.datetime.fromtimestamp(
        window_start + LOGIN_WINDOW_SECONDS,
        tz=dt.timezone.utc,
    ).replace(tzinfo=None)
    key = hashlib.sha256(
        f"{client_ip}:{email}:{window_start}".encode("utf-8")
    ).hexdigest()
    return key, window_end


def _record_login_attempt(email: str, client_ip: str, db) -> int:
    now = dt.datetime.now(dt.timezone.utc)
    key, expires_at = _login_bucket(email, client_ip, now)
    insert = pg_insert if db.bind.dialect.name == "postgresql" else sqlite_insert
    statement = insert(LoginAttempt).values(key=key, attempts=1, expires_at=expires_at)
    statement = statement.on_conflict_do_update(
        index_elements=[LoginAttempt.key],
        set_={"attempts": LoginAttempt.attempts + 1},
    ).returning(LoginAttempt.attempts)
    attempts = db.scalar(statement)
    db.commit()
    return attempts


def _clear_login_attempts(email: str, client_ip: str, db) -> None:
    key, _ = _login_bucket(email, client_ip, dt.datetime.now(dt.timezone.utc))
    db.execute(delete(LoginAttempt).where(LoginAttempt.key == key))
    db.commit()


# `def` (não `async def`): o bcrypt é CPU-bound e o acesso ao banco é síncrono;
# o FastAPI roda em threadpool e o event loop (WebSocket) continua livre.
@router.post("/login")
def login(body: LoginIn, request: Request, db=Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    attempts = _record_login_attempt(body.email, client_ip, db)
    account_attempts = _record_login_attempt(body.email, "*", db)
    if attempts > LOGIN_MAX_ATTEMPTS or account_attempts > LOGIN_MAX_ATTEMPTS_PER_ACCOUNT:
        log.warning("Login bloqueado: ip=%s tentativas=%s", client_ip, attempts)
        now = dt.datetime.now(dt.timezone.utc)
        _, window_end = _login_bucket(body.email, client_ip, now)
        retry_after = max(1, math.ceil((window_end - now.replace(tzinfo=None)).total_seconds()))
        raise HTTPException(
            429,
            "Muitas tentativas de login. Tente novamente após alguns minutos.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.scalar(select(User).where(User.email == body.email))
    password_ok = verify_password(
        body.password, user.senha_hash if user else _DUMMY_PASSWORD_HASH
    )
    if not user or not password_ok:
        log.warning("Falha de login: ip=%s tentativa=%s", client_ip, attempts)
        raise HTTPException(401, "E-mail ou senha incorretos.")
    if user.pendente_aprovacao:
        raise HTTPException(
            403,
            "Sua conta está aguardando aprovação de um administrador e definição de setor.",
        )
    if not user.ativo:
        log.warning("Login em conta inativa: ip=%s", client_ip)
        raise HTTPException(401, "E-mail ou senha incorretos.")
    _clear_login_attempts(body.email, client_ip, db)
    _clear_login_attempts(body.email, "*", db)
    user = resolve_user(user, db)
    return {
        "access_token": create_token(
            user["email"],
            user["papel"],
            user["auth_version"],
            user.get("tenant_key") or "default",
        ),
        "token_type": "bearer",
        "user": UsuarioOut.model_validate(user),
    }


@router.post("/cadastro", status_code=201, response_model=CadastroOut)
def cadastro(
    body: CadastroIn,
    request: Request,
    background: BackgroundTasks,
    db=Depends(get_db),
):
    client_ip = request.client.host if request.client else "unknown"
    signup_attempts = _record_login_attempt("__cadastro__", client_ip, db)
    if signup_attempts > CADASTRO_MAX_ATTEMPTS_PER_IP:
        log.warning("Cadastro bloqueado por rate-limit: ip=%s tentativas=%s", client_ip, signup_attempts)
        raise HTTPException(
            429,
            "Muitas solicitações de cadastro. Tente novamente em alguns minutos.",
        )

    roles = list(db.scalars(select(Role).where(Role.ativo.is_(True))))
    lowest_role = get_lowest_permission_role(roles)
    if not lowest_role:
        raise HTTPException(503, "Nenhuma role ativa disponível para cadastro.")

    if db.scalar(select(User.id).where(User.email == body.email)):
        raise HTTPException(409, "E-mail já cadastrado.")
    if db.scalar(select(User.id).where(User.cpf == body.cpf)):
        raise HTTPException(409, "CPF já cadastrado.")

    nome_completo = f"{body.nome} {body.sobrenome}".strip()
    user = User(
        nome=nome_completo,
        sobrenome=body.sobrenome,
        email=body.email,
        telefone=body.telefone,
        cpf=body.cpf,
        senha_hash=hash_password(body.senha),
        papel=lowest_role.chave,
        departamento_chave=None,
        ativo=False,
        pendente_aprovacao=True,
        criado_em=utcnow(),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "E-mail ou CPF já cadastrado.") from exc

    resolved = resolve_user(user, db)
    background.add_task(manager.broadcast, {
        "tipo": "novo_cadastro_pendente",
        "mensagem": f"Novo cadastro pendente de aprovação: {resolved['nome']} ({resolved['email']}).",
        "usuario_id": resolved["id"],
        "tenant_key": resolved.get("tenant_key") or "default",
        "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
    })
    return {
        "pendente_aprovacao": True,
        "mensagem": "Cadastro enviado! Aguarde um administrador aprovar sua conta e definir seu setor.",
        "user": UsuarioOut.model_validate(resolved),
    }


@router.post("/ws-ticket", response_model=WSTicketOut)
def criar_ws_ticket(
    user: dict = Depends(require_permission("protocolos.read")),
    db=Depends(get_db),
):
    ensure_human_user(user)
    return {
        "ticket": issue_ws_ticket(user, db),
        "expires_in": WS_TICKET_TTL_SECONDS,
    }


@router.get("/me", response_model=UsuarioOut)
def me(user: dict = Depends(get_current_user)):
    ensure_human_user(user)
    return user


@router.patch("/me", response_model=UsuarioOut)
def atualizar_perfil(
    body: PerfilUpdateIn,
    user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    ensure_human_user(user)
    account = db.get(User, user["id"])
    if not account:
        raise HTTPException(404, "Usuário não encontrado.")

    fields = body.model_dump(exclude_unset=True)
    if not fields:
        return resolve_user(account, db)

    if "nome" in fields:
        if fields["nome"] is None or not fields["nome"].strip():
            raise HTTPException(400, "O nome não pode ficar vazio.")
        fields["nome"] = fields["nome"].strip()
    if "status_presenca" in fields and fields["status_presenca"] is None:
        raise HTTPException(400, "O status de presença não pode ser nulo.")

    nome_mudou = "nome" in fields and fields["nome"] != account.nome
    for field, value in fields.items():
        setattr(account, field, value)

    if nome_mudou:
        db.execute(
            update(Protocol)
            .where(Protocol.responsavel_user_id == account.id)
            .values(responsavel_nome=account.nome)
        )

    db.commit()
    return resolve_user(account, db)


@router.post("/trocar-senha")
def trocar_senha(
    body: TrocarSenhaIn,
    background: BackgroundTasks,
    user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    ensure_human_user(user)
    if not verify_password(body.senha_atual, user["senha_hash"]):
        raise HTTPException(400, "Senha atual incorreta.")
    account = db.get(User, user["id"])
    account.senha_hash = hash_password(body.senha_nova)
    account.auth_version += 1
    db.commit()
    background.add_task(manager.disconnect_user, account.id)
    return {"mensagem": "Senha alterada."}


@router.post("/forgot-password")
def forgot_password(
    body: ForgotPasswordIn,
    request: Request,
    background: BackgroundTasks,
    db=Depends(get_db),
):
    client_ip = request.client.host if request.client else "unknown"
    ip_attempts = _record_login_attempt("__forgot_password__", client_ip, db)
    email_attempts = _record_login_attempt(f"__forgot_password__:{body.email}", "*", db)
    if (
        ip_attempts > FORGOT_PASSWORD_MAX_ATTEMPTS_PER_IP
        or email_attempts > FORGOT_PASSWORD_MAX_ATTEMPTS_PER_EMAIL
    ):
        log.warning("Recuperação de senha bloqueada por rate-limit: ip=%s", client_ip)
        now = dt.datetime.now(dt.timezone.utc)
        _, window_end = _login_bucket("__forgot_password__", client_ip, now)
        retry_after = max(1, math.ceil((window_end - now.replace(tzinfo=None)).total_seconds()))
        raise HTTPException(
            429,
            "Muitas solicitações de recuperação de senha. Tente novamente em alguns minutos.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.scalar(
        select(User).where(
            User.email == body.email,
            User.ativo.is_(True),
            User.pendente_aprovacao.is_(False),
        )
    )
    if user:
        raw_token, expires_minutes = issue_password_reset_token(user, db)
        background.add_task(
            send_password_reset_email,
            to_email=user.email,
            nome=user.nome,
            token=raw_token,
            expires_minutes=expires_minutes,
        )
    return {"mensagem": FORGOT_PASSWORD_GENERIC_MESSAGE}


@router.post("/reset-password")
def reset_password(
    body: ResetPasswordIn,
    request: Request,
    background: BackgroundTasks,
    db=Depends(get_db),
):
    client_ip = request.client.host if request.client else "unknown"
    reset_attempts = _record_login_attempt("__reset_password__", client_ip, db)
    if reset_attempts > RESET_PASSWORD_MAX_ATTEMPTS_PER_IP:
        log.warning("Redefinição de senha bloqueada por rate-limit: ip=%s", client_ip)
        now = dt.datetime.now(dt.timezone.utc)
        _, window_end = _login_bucket("__reset_password__", client_ip, now)
        retry_after = max(1, math.ceil((window_end - now.replace(tzinfo=None)).total_seconds()))
        raise HTTPException(
            429,
            "Muitas tentativas de redefinição de senha. Tente novamente em alguns minutos.",
            headers={"Retry-After": str(retry_after)},
        )

    user_id = consume_password_reset_token(body.token, db)
    if user_id is None:
        db.rollback()
        raise HTTPException(400, "Token de recuperação inválido ou expirado.")

    account = db.scalar(
        select(User).where(
            User.id == user_id,
            User.ativo.is_(True),
            User.pendente_aprovacao.is_(False),
        )
    )
    if not account:
        db.rollback()
        raise HTTPException(400, "Token de recuperação inválido ou expirado.")

    now = utcnow()
    account.senha_hash = hash_password(body.senha_nova)
    account.auth_version += 1
    db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == account.id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    db.commit()
    _clear_login_attempts(account.email, client_ip, db)
    _clear_login_attempts(account.email, "*", db)
    background.add_task(manager.disconnect_user, account.id)
    return {"mensagem": "Senha redefinida com sucesso. Faça login com sua nova senha."}
