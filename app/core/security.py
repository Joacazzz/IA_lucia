import hashlib
import secrets
import datetime as dt
from typing import Optional

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from passlib.context import CryptContext
from pymongo import ReturnDocument

from .config import settings
from ..db.database import get_db

ALGORITHM = "HS256"

_pwd = CryptContext(schemes=["bcrypt"], deprecated="auto", bcrypt__rounds=12)
_bearer = HTTPBearer(auto_error=False)
WS_TICKET_TTL_SECONDS = 60


def hash_password(plain: str) -> str:
    return _pwd.hash(plain[:72])


def verify_password(plain: str, hashed: str) -> bool:
    return _pwd.verify(plain[:72], hashed)


def create_token(email: str, papel: str) -> str:
    exp = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=settings.TOKEN_HORAS)
    return jwt.encode({"sub": email, "papel": papel, "exp": exp}, settings.SECRET_KEY, algorithm=ALGORITHM)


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
    db.ws_tickets.insert_one({
        "_id": _ticket_digest(ticket),
        "email": user["email"],
        "expires_at": expires_at,
    })
    return ticket


def consume_ws_ticket(ticket: str, db) -> Optional[dict]:
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    return db.ws_tickets.find_one_and_delete({
        "_id": _ticket_digest(ticket),
        "expires_at": {"$gt": now},
    })


def _unauthorized() -> HTTPException:
    return HTTPException(401, "Token inválido ou expirado.", headers={"WWW-Authenticate": "Bearer"})


def resolve_user(user: dict, db) -> dict:
    role = db.roles.find_one({"chave": user.get("papel"), "ativo": True}, {"_id": 0})
    resolved = dict(user)
    resolved["papel_nome"] = role.get("nome", user["papel"]) if role else user["papel"]
    resolved["permissoes"] = role.get("permissoes", []) if role else []
    return resolved


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    db=Depends(get_db),
) -> dict:
    if not credentials:
        raise _unauthorized()
    payload = decode_token(credentials.credentials)
    email = payload.get("sub") if payload else None
    if not email:
        raise _unauthorized()
    user = db.usuarios.find_one({"email": email, "ativo": True})
    if not user:
        raise _unauthorized()
    return resolve_user(user, db)


def require_permission(permission: str):
    def verificar(user: dict = Depends(get_current_user)) -> dict:
        if permission not in user.get("permissoes", []):
            raise HTTPException(403, "Você não possui permissão para esta ação.")
        return user

    return verificar


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if "usuarios.create" not in user.get("permissoes", []):
        raise HTTPException(403, "Você não possui permissão para esta ação.")
    return user
