"""Serviço central de webhooks de saída (alertas críticos, SLA e integrações externas)."""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import logging
import time
import urllib.error
import urllib.request
import uuid
from typing import Any, Callable, Optional

from ..core.config import settings
from ..db.models import Protocol
from .access_service import protocol_departments

log = logging.getLogger("lucia.webhooks")

_RETRYABLE_HTTP_STATUSES = frozenset({408, 429, 500, 502, 503, 504})


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Bloqueia redirecionamentos: evita que o webhook seja desviado (SSRF via 30x)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


_webhook_opener = urllib.request.build_opener(_NoRedirectHandler)


def _utc_iso(value: dt.datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value.isoformat()


def sign_webhook_payload(body: bytes, secret: str) -> str:
    """Gera o valor do header X-Lucia-Signature (sha256=<hex>)."""
    signature = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={signature}"


def build_protocol_alert_payload(
    protocol: Protocol,
    *,
    tipo: str,
    severidade: str,
    mensagem: str,
    origem_nome: str | None = None,
    destino_nome: str | None = None,
    timestamp: dt.datetime | None = None,
    extra: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Monta payload padronizado de protocolo para consumo por agentes externos (ex.: Hermes)."""
    agora = timestamp or dt.datetime.now(dt.timezone.utc)
    payload: dict[str, Any] = {
        "tipo": tipo,
        "severidade": severidade,
        "mensagem": mensagem,
        "protocolo": protocol.numero,
        "protocolo_id": protocol.id,
        "status": protocol.status,
        "workflow_state": protocol.workflow_state,
        "prioridade": protocol.prioridade,
        "critico": bool(protocol.critico),
        "descricao": (protocol.descricao or "")[:1000],
        "modelo_nome": protocol.modelo_nome,
        "dados_formulario": protocol.dados_formulario,
        "departamento_origem": protocol.departamento_origem_chave,
        "departamento": protocol.departamento_chave,
        "departamentos": list(protocol_departments(protocol)),
        "criado_por_user_id": protocol.criado_por_user_id,
        "criado_por_nome": protocol.criado_por_nome,
        "responsavel_user_id": protocol.responsavel_user_id,
        "responsavel_nome": protocol.responsavel_nome,
        "sla_horas": protocol.sla_horas,
        "sla_due_at": _utc_iso(protocol.sla_due_at),
        "timestamp": _utc_iso(agora),
    }
    if origem_nome:
        payload["departamento_origem_nome"] = origem_nome
    if destino_nome:
        payload["departamento_nome"] = destino_nome
    if extra:
        payload.update(extra)
    return payload


def dispatch_webhook(
    url: str,
    payload: dict[str, Any],
    secret: str = "",
    *,
    max_retries: Optional[int] = None,
    backoff_seconds: Optional[float] = None,
    timeout_seconds: Optional[int] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> bool:
    """Envia alerta JSON para o webhook HTTP(S) configurado pelo administrador.

    Segurança (anti-SSRF): somente a URL definida em ``ALERT_WEBHOOK_URL`` é aceita.
    URLs vindas de payloads de usuários/IA nunca são chamadas pelo servidor.
    """
    configured = (settings.ALERT_WEBHOOK_URL or "").strip()
    if not url or not configured or url.strip() != configured:
        if url:
            log.warning("Webhook bloqueado: destino diferente de ALERT_WEBHOOK_URL.")
        return False
    if not url.startswith(("http://", "https://")):
        return False

    body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
    delivery_id = uuid.uuid4().hex
    event_type = str(payload.get("tipo") or "evento")[:80]
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Lucia-Workflow-Engine/2.2",
        "X-Lucia-Event": event_type,
        "X-Lucia-Delivery": delivery_id,
    }
    if secret:
        headers["X-Lucia-Signature"] = sign_webhook_payload(body, secret)

    attempts = max(1, settings.ALERT_WEBHOOK_MAX_RETRIES if max_retries is None else max_retries)
    base_backoff = (
        settings.ALERT_WEBHOOK_RETRY_BACKOFF_SECONDS
        if backoff_seconds is None
        else backoff_seconds
    )
    timeout = (
        settings.ALERT_WEBHOOK_TIMEOUT_SECONDS
        if timeout_seconds is None
        else timeout_seconds
    )

    for attempt in range(attempts):
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with _webhook_opener.open(req, timeout=timeout) as resp:
                status = getattr(resp, "status", 200)
                if 200 <= status < 300:
                    return True
                retryable = status in _RETRYABLE_HTTP_STATUSES
                log.warning(
                    "Webhook respondeu HTTP %s (evento=%s delivery=%s tentativa=%s/%s).",
                    status,
                    event_type,
                    delivery_id,
                    attempt + 1,
                    attempts,
                )
                if not retryable:
                    return False
        except urllib.error.HTTPError as exc:
            status = getattr(exc, "code", 0)
            retryable = status in _RETRYABLE_HTTP_STATUSES
            log.warning(
                "Webhook retornou HTTPError %s (evento=%s delivery=%s tentativa=%s/%s).",
                status,
                event_type,
                delivery_id,
                attempt + 1,
                attempts,
            )
            if not retryable:
                return False
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            log.warning(
                "Falha ao disparar webhook (%s evento=%s delivery=%s tentativa=%s/%s): %s",
                url,
                event_type,
                delivery_id,
                attempt + 1,
                attempts,
                exc,
            )

        if attempt + 1 < attempts and base_backoff > 0:
            sleep_fn(base_backoff * (2 ** attempt))

    return False


def dispatch_configured_webhook(payload: dict[str, Any]) -> bool:
    """Dispara o webhook global configurado em ALERT_WEBHOOK_URL, se definido."""
    url = (settings.ALERT_WEBHOOK_URL or "").strip()
    if not url:
        return False
    return dispatch_webhook(url, payload, settings.ALERT_WEBHOOK_SECRET)
