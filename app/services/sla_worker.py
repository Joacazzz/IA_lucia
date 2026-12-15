"""Worker agendado de deadlines, SLA, protocolos parados e escalonamento."""
import asyncio
import datetime as dt
import hashlib
import hmac
import json
import logging
import urllib.error
import urllib.request
from typing import Callable, Optional

from sqlalchemy import select

from ..core.config import settings
from ..core.time import utcnow
from ..db import database
from ..db.models import Protocol
from .access_service import protocol_departments
from .notification_service import notify_sla_event
from .realtime_service import manager
from .workflow_service import record_history

log = logging.getLogger("lucia.sla_worker")


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Bloqueia redirecionamentos: evita que o webhook seja desviado (SSRF via 30x)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


_webhook_opener = urllib.request.build_opener(_NoRedirectHandler)


def dispatch_webhook(url: str, payload: dict, secret: str = "") -> bool:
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
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Lucia-Workflow-Engine/2.1",
    }
    if secret:
        signature = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
        headers["X-Lucia-Signature"] = f"sha256={signature}"
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with _webhook_opener.open(req, timeout=5) as resp:
            return 200 <= getattr(resp, "status", 200) < 300
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        log.warning("Falha ao disparar webhook (%s): %s", url, exc)
        return False


def _utc_iso(value: dt.datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value.isoformat()


def scan_deadlines_and_escalate(
    db,
    *,
    now: Optional[dt.datetime] = None,
    warning_minutes: Optional[int] = None,
    stalled_hours: Optional[int] = None,
    webhook_url: Optional[str] = None,
    webhook_secret: Optional[str] = None,
    webhook_sender: Optional[Callable[[str, dict, str], bool]] = None,
) -> tuple[dict, list[dict]]:
    """Varre protocolos ativos e dispara alertas preventivos de SLA, estouro e inatividade."""
    agora = (now or utcnow())
    if agora.tzinfo is not None:
        agora = agora.astimezone(dt.timezone.utc).replace(tzinfo=None)

    warn_min = settings.SLA_WARNING_MINUTES if warning_minutes is None else warning_minutes
    stalled_h = settings.STALLED_PROTOCOL_HOURS if stalled_hours is None else stalled_hours
    target_webhook = settings.ALERT_WEBHOOK_URL if webhook_url is None else webhook_url
    target_secret = settings.ALERT_WEBHOOK_SECRET if webhook_secret is None else webhook_secret
    sender = webhook_sender or dispatch_webhook

    protocolos = list(db.scalars(
        select(Protocol).where(
            Protocol.workflow_state != "CONCLUIDO",
            Protocol.status.notin_(("Resolvido", "Cancelado")),
        )
    ))

    alertas_pre_sla = 0
    escalonamentos_sla = 0
    alertas_parados = 0
    ws_events: list[dict] = []

    warning_horizon = agora + dt.timedelta(minutes=warn_min)
    stalled_cutoff = agora - dt.timedelta(hours=stalled_h)

    for p in protocolos:
        deps = list(protocol_departments(p))

        # 1. Alerta preventivo antes de estourar o SLA (ignora protocolos com SLA pausado)
        if (
            p.sla_due_at is not None
            and p.sla_paused_at is None
            and p.sla_warning_sent_at is None
            and agora < p.sla_due_at <= warning_horizon
        ):
            minutos_restantes = max(1, int((p.sla_due_at - agora).total_seconds() // 60))
            p.sla_warning_sent_at = agora
            alertas_pre_sla += 1
            record_history(
                db,
                p,
                event="sla_warning",
                actor_id=0,
                actor_nome="Worker SLA",
                actor_role="sistema",
                trigger_type="worker",
                trigger_source="worker:sla_monitor",
                from_state=p.workflow_state,
                to_state=p.workflow_state,
                details={
                    "sla_due_at": _utc_iso(p.sla_due_at),
                    "minutos_restantes": minutos_restantes,
                },
                created_at=agora,
            )
            msg_warn = (
                f"SLA próximo do vencimento no protocolo {p.numero} "
                f"({minutos_restantes} min restantes)."
            )
            notify_sla_event(
                db,
                p,
                tipo="sla_alerta",
                titulo=f"SLA próximo do vencimento · {p.numero}",
                mensagem=msg_warn,
                severidade="warning",
                include_admins=False,
                created_at=agora,
            )
            ws_events.append({
                "tipo": "sla_alerta",
                "severidade": "warning",
                "mensagem": msg_warn,
                "protocolo": p.numero,
                "workflow_state": p.workflow_state,
                "departamento": p.departamento_chave,
                "departamentos": deps,
                "criado_por_user_id": p.criado_por_user_id,
                "sla_due_at": _utc_iso(p.sla_due_at),
                "timestamp": _utc_iso(agora),
            })

        # 2. Estouro de SLA + escalonamento (ignora protocolos com SLA pausado)
        if (
            p.sla_due_at is not None
            and p.sla_paused_at is None
            and p.sla_breached_sent_at is None
            and p.sla_due_at <= agora
        ):
            atraso_minutos = max(0, int((agora - p.sla_due_at).total_seconds() // 60))
            p.sla_breached_sent_at = agora
            p.escalonado_em = p.escalonado_em or agora
            escalonamentos_sla += 1
            record_history(
                db,
                p,
                event="sla_escalated",
                actor_id=0,
                actor_nome="Worker SLA",
                actor_role="sistema",
                trigger_type="worker",
                trigger_source="worker:sla_monitor",
                from_state=p.workflow_state,
                to_state=p.workflow_state,
                details={
                    "sla_due_at": _utc_iso(p.sla_due_at),
                    "atraso_minutos": atraso_minutos,
                },
                created_at=agora,
            )
            msg_breach = (
                f"Escalonamento: protocolo {p.numero} ultrapassou o SLA "
                f"(atraso de {atraso_minutos} min)."
            )
            notify_sla_event(
                db,
                p,
                tipo="sla_escalonado",
                titulo=f"SLA ultrapassado · {p.numero}",
                mensagem=msg_breach,
                severidade="critical",
                include_admins=True,
                created_at=agora,
            )
            ws_events.append({
                "tipo": "sla_escalonado",
                "severidade": "critical",
                "mensagem": msg_breach,
                "protocolo": p.numero,
                "workflow_state": p.workflow_state,
                "departamento": p.departamento_chave,
                "departamentos": deps,
                "criado_por_user_id": p.criado_por_user_id,
                "sla_due_at": _utc_iso(p.sla_due_at),
                "timestamp": _utc_iso(agora),
            })

        # 3. Protocolo parado além do limite de inatividade
        if (
            p.atualizado_em is not None
            and p.stalled_alert_sent_at is None
            and p.atualizado_em <= stalled_cutoff
        ):
            horas_parado = round((agora - p.atualizado_em).total_seconds() / 3600, 1)
            p.stalled_alert_sent_at = agora
            p.escalonado_em = p.escalonado_em or agora
            alertas_parados += 1
            record_history(
                db,
                p,
                event="protocol_stalled",
                actor_id=0,
                actor_nome="Worker SLA",
                actor_role="sistema",
                trigger_type="worker",
                trigger_source="worker:sla_monitor",
                from_state=p.workflow_state,
                to_state=p.workflow_state,
                details={
                    "estado": p.workflow_state,
                    "horas_parado": horas_parado,
                },
                created_at=agora,
            )
            msg_stalled = (
                f"Protocolo {p.numero} parado em {p.workflow_state} "
                f"há {horas_parado} h — escalonado para atenção."
            )
            notify_sla_event(
                db,
                p,
                tipo="protocolo_parado",
                titulo=f"Protocolo parado · {p.numero}",
                mensagem=msg_stalled,
                severidade="warning",
                include_admins=True,
                created_at=agora,
            )
            ws_events.append({
                "tipo": "protocolo_parado",
                "severidade": "warning",
                "mensagem": msg_stalled,
                "protocolo": p.numero,
                "workflow_state": p.workflow_state,
                "departamento": p.departamento_chave,
                "departamentos": deps,
                "criado_por_user_id": p.criado_por_user_id,
                "timestamp": _utc_iso(agora),
            })

    if ws_events:
        db.commit()

    webhooks_enviados = 0
    if target_webhook:
        for ev in ws_events:
            if sender(target_webhook, ev, target_secret):
                webhooks_enviados += 1

    summary = {
        "verificados": len(protocolos),
        "alertas_pre_sla": alertas_pre_sla,
        "escalonamentos_sla": escalonamentos_sla,
        "alertas_parados": alertas_parados,
        "webhooks_enviados": webhooks_enviados,
        "eventos": ws_events,
    }
    return summary, ws_events


def _run_sync_scan() -> list[dict]:
    with database.SessionLocal() as db:
        _, events = scan_deadlines_and_escalate(db)
        return events


async def run_sla_worker_loop(stop_event: asyncio.Event) -> None:
    """Loop periódico em background para monitorar SLAs e protocolos parados."""
    interval = max(5, int(settings.SLA_CHECK_INTERVAL_SECONDS))
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
            break
        except asyncio.TimeoutError:
            pass
        try:
            events = await asyncio.to_thread(_run_sync_scan)
            for ev in events:
                await manager.broadcast(ev)
        except Exception:
            log.exception("Erro na execução periódica do worker de SLA.")
