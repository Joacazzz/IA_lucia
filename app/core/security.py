import hashlib
import secrets
import datetime as dt
from typing import Optional

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from passlib.context import CryptContext
from sqlalchemy import delete, select, update

from .config import settings
from ..db.database import get_db
from .time import utcnow
from ..db.models import Department, PasswordResetToken, Role, User, WSTicket

ALGORITHM = "HS256"

_pwd = CryptContext(schemes=["bcrypt"], deprecated="auto", bcrypt__rounds=12)
_bearer = HTTPBearer(auto_error=False)
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
WS_TICKET_TTL_SECONDS = 60
PASSWORD_RESET_TOKEN_BYTES = 32
HERMES_SERVICE_PERMISSIONS = tuple(sorted({
    "protocolos.read",
    "protocolos.read_all",
    "protocolos.create",
    "protocolos.comment",
    "departamentos.read",
    "dashboard.read",
}))


def hash_password(plain: str) -> str:
    return _pwd.hash(plain[:72])


def verify_password(plain: str, hashed: str) -> bool:
    return _pwd.verify(plain[:72], hashed)


def create_token(
    email: str,
    papel: str,
    auth_version: int = 0,
    tenant_key: str = "default",
) -> str:
    exp = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=settings.TOKEN_HORAS)
    return jwt.encode(
        {
            "sub": email,
            "papel": papel,
            "tenant": tenant_key,
            "auth_version": auth_version,
            "exp": exp,
        },
        settings.SECRET_KEY,
        algorithm=ALGORITHM,
    )


def decode_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None


def _ticket_digest(ticket: str) -> str:
    return hashlib.sha256(ticket.encode("utf-8")).hexdigest()


def issue_ws_ticket(user: dict, db) -> str:
    ticket = secrets.token_urlsafe(32)
    expires_at = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(
        seconds=WS_TICKET_TTL_SECONDS
    )
    db.add(WSTicket(
        digest=_ticket_digest(ticket),
        email=user["email"],
        expires_at=expires_at,
    ))
    db.commit()
    return ticket


def consume_ws_ticket(ticket: str, db) -> Optional[dict]:
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    ticket_data = db.execute(
        delete(WSTicket)
        .where(WSTicket.digest == _ticket_digest(ticket), WSTicket.expires_at > now)
        .returning(WSTicket.email, WSTicket.expires_at)
    ).first()
    db.commit()
    return {"email": ticket_data.email, "expires_at": ticket_data.expires_at} if ticket_data else None


def password_reset_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_password_reset_token(
    user: User,
    db,
    *,
    ttl_minutes: Optional[int] = None,
) -> tuple[str, int]:
    minutes = settings.PASSWORD_RESET_TOKEN_MINUTES if ttl_minutes is None else ttl_minutes
    now = utcnow()
    expires_at = now + dt.timedelta(minutes=minutes)
    db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    raw_token = secrets.token_urlsafe(PASSWORD_RESET_TOKEN_BYTES)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=password_reset_digest(raw_token),
            expires_at=expires_at,
            used_at=None,
            created_at=now,
        )
    )
    db.commit()
    return raw_token, minutes


def consume_password_reset_token(
    token: str,
    db,
    *,
    now: Optional[dt.datetime] = None,
) -> Optional[int]:
    """Marca o token como usado atomicamente e retorna o user_id sem efetuar commit."""
    current = now or utcnow()
    return db.scalar(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.token_hash == password_reset_digest(token),
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > current,
        )
        .values(used_at=current)
        .returning(PasswordResetToken.user_id)
    )


def _unauthorized() -> HTTPException:
    return HTTPException(401, "Token inválido ou expirado.", headers={"WWW-Authenticate": "Bearer"})


def _match_hermes_api_key(candidate: Optional[str]) -> bool:
    configured = (settings.HERMES_API_KEY or "").strip()
    if not configured or not candidate:
        return False
    return secrets.compare_digest(candidate.strip(), configured)


def build_hermes_service_principal() -> dict:
    """Principal sintético com escopo mínimo para o agente Hermes (ler, abrir, comentar)."""
    nome = (settings.HERMES_ACTOR_NAME or "Agente Hermes").strip() or "Agente Hermes"
    tenant = (settings.HERMES_TENANT_KEY or "default").strip() or "default"
    dept = (settings.HERMES_DEFAULT_ORIGIN_DEPARTMENT or "").strip() or None
    return {
        "id": None,
        "nome": nome,
        "email": "hermes@service.local",
        "papel": "service_agent",
        "papel_nome": "Agente de Integração",
        "tenant_key": tenant,
        "departamento_chave": dept,
        "departamento_nome": None,
        "departamento_icone": None,
        "status_presenca": "disponivel",
        "ativo": True,
        "is_service": True,
        "service_name": "hermes",
        "permissoes": list(HERMES_SERVICE_PERMISSIONS),
    }


def ensure_human_user(user: dict) -> dict:
    if user.get("is_service"):
        raise HTTPException(403, "Esta operação não está disponível para contas de serviço.")
    return user


def resolve_user(user: dict, db) -> dict:
    if isinstance(user, User):
        resolved = {column.name: getattr(user, column.name) for column in User.__table__.columns}
    else:
        resolved = dict(user)
    role = db.scalar(
        select(Role).where(Role.chave == resolved.get("papel"), Role.ativo.is_(True))
    )
    resolved["papel_nome"] = role.nome if role else resolved["papel"]
    resolved["permissoes"] = role.permissoes if role else []
    dept_key = resolved.get("departamento_chave")
    if dept_key:
        dept = db.scalar(select(Department).where(Department.chave == dept_key))
        resolved["departamento_nome"] = dept.nome if dept else dept_key
        resolved["departamento_icone"] = dept.icone if dept else None
    else:
        resolved["departamento_nome"] = None
        resolved["departamento_icone"] = None
    if not resolved.get("status_presenca"):
        resolved["status_presenca"] = "disponivel"
    return resolved


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    api_key: Optional[str] = Depends(_api_key_header),
    db=Depends(get_db),
) -> dict:
    if api_key is not None:
        if not _match_hermes_api_key(api_key):
            raise _unauthorized()
        return build_hermes_service_principal()
    if not credentials:
        raise _unauthorized()
    if _match_hermes_api_key(credentials.credentials):
        return build_hermes_service_principal()
    payload = decode_token(credentials.credentials)
    email = payload.get("sub") if payload else None
    if not email:
        raise _unauthorized()
    user = db.scalar(select(User).where(User.email == email, User.ativo.is_(True)))
    if not user or payload.get("auth_version", 0) != user.auth_version:
        raise _unauthorized()
    token_tenant = payload.get("tenant")
    if token_tenant is not None and token_tenant != (user.tenant_key or "default"):
        raise _unauthorized()
    return resolve_user(user, db)


def require_permission(permission: str):
    def verificar(user: dict = Depends(get_current_user)) -> dict:
        if permission not in user.get("permissoes", []):
            raise HTTPException(403, "Você não possui permissão para esta ação.")
        return user

    return verificar


def require_any_permission(*permissions: str):
    required = set(permissions)

    def verificar(user: dict = Depends(get_current_user)) -> dict:
        if not (required & set(user.get("permissoes", []))):
            raise HTTPException(403, "Você não possui permissão para esta ação.")
        return user

    return verificar


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    perms = set(user.get("permissoes", []))
    if not ({"usuarios.create", "users:manage_ops", "users:manage_all"} & perms):
        raise HTTPException(403, "Você não possui permissão para esta ação.")
    return user
