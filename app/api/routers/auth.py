import datetime as dt
import hashlib
import math

from fastapi import APIRouter, Depends, HTTPException, Request
from pymongo import ReturnDocument

from ...core.security import (
    WS_TICKET_TTL_SECONDS,
    create_token,
    get_current_user,
    hash_password,
    issue_ws_ticket,
    resolve_user,
    require_permission,
    verify_password,
)
from ...db.database import get_db
from ...schemas import LoginIn, TrocarSenhaIn, UsuarioOut, WSTicketOut

router = APIRouter(prefix="/auth", tags=["Auth"])
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_MAX_ATTEMPTS = 5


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
    attempt = db.login_attempts.find_one_and_update(
        {"_id": key},
        {
            "$inc": {"attempts": 1},
            "$setOnInsert": {"expires_at": expires_at},
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return attempt["attempts"]


def _clear_login_attempts(email: str, client_ip: str, db) -> None:
    key, _ = _login_bucket(email, client_ip, dt.datetime.now(dt.timezone.utc))
    db.login_attempts.delete_one({"_id": key})


# `def` (não `async def`): o bcrypt é CPU-bound e o acesso ao banco é síncrono;
# o FastAPI roda em threadpool e o event loop (WebSocket) continua livre.
@router.post("/login")
def login(body: LoginIn, request: Request, db=Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    attempts = _record_login_attempt(body.email, client_ip, db)
    if attempts > LOGIN_MAX_ATTEMPTS:
        now = dt.datetime.now(dt.timezone.utc)
        _, window_end = _login_bucket(body.email, client_ip, now)
        retry_after = max(1, math.ceil((window_end - now.replace(tzinfo=None)).total_seconds()))
        raise HTTPException(
            429,
            "Muitas tentativas de login. Tente novamente após alguns minutos.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.usuarios.find_one({"email": body.email, "ativo": True})
    if not user or not verify_password(body.password, user["senha_hash"]):
        raise HTTPException(401, "E-mail ou senha incorretos.")
    _clear_login_attempts(body.email, client_ip, db)
    user = resolve_user(user, db)
    return {
        "access_token": create_token(user["email"], user["papel"]),
        "token_type": "bearer",
        "user": UsuarioOut.model_validate(user),
    }


@router.post("/ws-ticket", response_model=WSTicketOut)
def criar_ws_ticket(
    user: dict = Depends(require_permission("protocolos.read")),
    db=Depends(get_db),
):
    return {
        "ticket": issue_ws_ticket(user, db),
        "expires_in": WS_TICKET_TTL_SECONDS,
    }


@router.get("/me", response_model=UsuarioOut)
def me(user: dict = Depends(get_current_user)):
    return user


@router.post("/trocar-senha")
def trocar_senha(body: TrocarSenhaIn, user: dict = Depends(get_current_user), db=Depends(get_db)):
    if not verify_password(body.senha_atual, user["senha_hash"]):
        raise HTTPException(400, "Senha atual incorreta.")
    db.usuarios.update_one({"id": user["id"]}, {"$set": {"senha_hash": hash_password(body.senha_nova)}})
    return {"mensagem": "Senha alterada."}
