"""Endpoints de Aprovação Humana (Human-in-the-Loop) e governança de workflows/SLA."""
import datetime as dt
import json
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy import case, or_, select

from ...core.access import protocol_departments, protocol_filter
from ...core.config import settings
from ...core.rbac import is_admin_or_master, is_master
from ...core.security import get_current_user, require_any_permission, require_permission
from ...core.workflow import (
    INTENT_RULES,
    WORKFLOW_STATES,
    WORKFLOW_TRANSITIONS,
    apply_workflow_transition,
    create_approval_request,
    record_history,
)
from ...db.database import get_db
from ...db.documents import utcnow
from ...db.models import ApprovalRequest, Department, Protocol
from ...schemas import (
    ApprovalAction,
    ApprovalStatus,
    AprovacaoCreateIn,
    AprovacaoDecisaoIn,
    AprovacaoOut,
    DepartamentoUpdate,
    SlaScanOut,
)
from ...services.memory import generate_protocol_snapshot
from ...services.realtime import manager
from ...services.sla_worker import dispatch_webhook, scan_deadlines_and_escalate

router = APIRouter(prefix="/aprovacoes", tags=["Aprovações"])
workflows_router = APIRouter(prefix="/workflows", tags=["Workflows"])


def _utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


_CONFIG_ALLOWED_FIELDS = frozenset({
    "nome", "icone", "ramal", "email", "horario", "descricao", "ativo", "sla_horas", "auto_atribuicao",
})
_CONFIG_MASTER_ONLY_FIELDS = frozenset({
    "nome", "icone", "ramal", "email", "horario", "descricao", "ativo",
})
_ALLOWED_CLOSE_STATUS = frozenset({"Resolvido", "Cancelado"})
_MAX_PAYLOAD_BYTES = 16_384


def _sanitize_config_payload(payload: dict) -> dict:
    """Valida o payload de alteração de setor pelo mesmo schema do PATCH (anti mass-assignment)."""
    unknown = set(payload or {}) - _CONFIG_ALLOWED_FIELDS
    if unknown:
        raise HTTPException(400, f"Campos não permitidos na configuração: {', '.join(sorted(unknown))}.")
    try:
        validated = DepartamentoUpdate.model_validate(payload or {})
    except ValidationError as exc:
        raise HTTPException(422, "Payload de configuração inválido.") from exc
    cleaned = validated.model_dump(exclude_unset=True, include=set(_CONFIG_ALLOWED_FIELDS))
    if "nome" in cleaned and not (cleaned["nome"] or "").strip():
        raise HTTPException(400, "O nome do departamento não pode ficar vazio.")
    if "ativo" in cleaned and cleaned["ativo"] is None:
        raise HTTPException(400, "O campo ativo não pode ser nulo.")
    return cleaned


def _approval_scope_filter(user: dict):
    perms = set(user.get("permissoes", []))
    if is_admin_or_master(user) or "aprovacoes.decide" in perms or "protocol:approve" in perms:
        return []
    conditions = [ApprovalRequest.solicitante_user_id == user["id"]]
    if user.get("departamento_chave"):
        conditions.append(ApprovalRequest.departamento_chave == user["departamento_chave"])
    return [or_(*conditions)]


@router.get("", response_model=list[AprovacaoOut])
def listar_aprovacoes(
    status: Optional[ApprovalStatus] = None,
    acao: Optional[ApprovalAction] = None,
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("aprovacoes.read", "protocol:approve")),
):
    conditions = _approval_scope_filter(user)
    if status:
        conditions.append(ApprovalRequest.status == status)
    if acao:
        conditions.append(ApprovalRequest.acao == acao)
    pending_first = case((ApprovalRequest.status == "PENDENTE", 0), else_=1)
    return list(db.scalars(
        select(ApprovalRequest)
        .where(*conditions)
        .order_by(pending_first, ApprovalRequest.criado_em.desc(), ApprovalRequest.id.desc())
    ))


@router.post("", status_code=201, response_model=AprovacaoOut)
def solicitar_aprovacao(
    body: AprovacaoCreateIn,
    background: BackgroundTasks,
    db=Depends(get_db),
    user: dict = Depends(get_current_user),
):
    permissoes = set(user.get("permissoes", []))
    protocol = None
    dept_key = body.departamento_chave
    payload = dict(body.payload or {})
    if len(json.dumps(payload, default=str)) > _MAX_PAYLOAD_BYTES:
        raise HTTPException(413, "Payload da solicitação muito grande.")

    if body.acao in {"encerrar_protocolo_critico", "notificacao_externa"}:
        if "protocolos.update" not in permissoes:
            raise HTTPException(403, "Você não possui permissão para esta ação.")
        if not body.protocolo_numero:
            raise HTTPException(400, "Informe o número do protocolo para esta solicitação.")
        protocol = db.scalar(
            select(Protocol).where(
                Protocol.numero == body.protocolo_numero,
                *protocol_filter(user),
            )
        )
        if not protocol:
            raise HTTPException(404, "Protocolo não encontrado.")
        dept_key = protocol.departamento_chave
    elif body.acao == "alterar_configuracao":
        if "departamentos.update" not in permissoes and "protocolos.update" not in permissoes:
            raise HTTPException(403, "Você não possui permissão para solicitar alteração de configuração.")
        if not dept_key:
            raise HTTPException(400, "Informe o departamento_chave da configuração a alterar.")
        dept = db.scalar(
            select(Department).where(Department.chave == dept_key, Department.ativo.is_(True))
        )
        if not dept:
            raise HTTPException(404, "Departamento não encontrado.")
        payload = _sanitize_config_payload(payload)
        if not payload:
            raise HTTPException(400, "Informe ao menos um campo de configuração.")
        if (_CONFIG_MASTER_ONLY_FIELDS & payload.keys()) and not is_master(user):
            raise HTTPException(
                403,
                "Somente usuários MASTER podem solicitar alterações cadastrais do departamento.",
            )
    if body.acao == "encerrar_protocolo_critico" and "target_status" in payload:
        if payload["target_status"] not in _ALLOWED_CLOSE_STATUS:
            raise HTTPException(400, "target_status inválido (use Resolvido ou Cancelado).")

    approval, ws_event = create_approval_request(
        db,
        acao=body.acao,
        payload=payload,
        solicitante_user=user,
        solicitante_tipo=body.solicitante_tipo,
        trigger_source=body.trigger_source,
        motivo=body.motivo,
        protocol=protocol,
        departamento_chave=dept_key,
    )
    db.commit()
    background.add_task(manager.broadcast, ws_event)
    return approval


@router.post("/{approval_id}/aprovar", response_model=AprovacaoOut)
def aprovar(
    approval_id: int,
    background: BackgroundTasks,
    body: AprovacaoDecisaoIn = AprovacaoDecisaoIn(),
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("aprovacoes.decide", "protocol:approve")),
):
    approval = db.get(ApprovalRequest, approval_id)
    if not approval:
        raise HTTPException(404, "Solicitação de aprovação não encontrada.")
    if approval.status != "PENDENTE":
        raise HTTPException(409, f"Esta solicitação já foi finalizada com status {approval.status}.")

    agora = utcnow()
    ws_events: list[dict] = []
    source = f"approval:#{approval.id}"

    if approval.acao == "encerrar_protocolo_critico":
        protocol = db.get(Protocol, approval.protocol_id) if approval.protocol_id else None
        if not protocol and approval.protocolo_numero:
            protocol = db.scalar(
                select(Protocol).where(Protocol.numero == approval.protocolo_numero)
            )
        if not protocol:
            raise HTTPException(404, "Protocolo associado à aprovação não encontrado.")
        target_status = approval.payload.get("target_status") or "Resolvido"
        if target_status not in _ALLOWED_CLOSE_STATUS:
            raise HTTPException(400, "target_status inválido na solicitação.")
        result = apply_workflow_transition(
            db,
            protocol,
            "CONCLUIDO",
            actor=user,
            trigger_type="approval",
            trigger_source=source,
            motivo=body.comentario or approval.motivo,
            target_status_override=target_status,
            extra_details={"aprovacao_id": approval.id},
            bypass_approval=True,
        )
        record_history(
            db,
            protocol,
            event="approval_approved",
            actor_id=user["id"],
            actor_nome=user["nome"],
            actor_role=user["papel"],
            trigger_type="approval",
            trigger_source=source,
            from_state=protocol.workflow_state,
            to_state=protocol.workflow_state,
            details={
                "aprovacao_id": approval.id,
                "acao": approval.acao,
                "comentario": body.comentario,
            },
            created_at=agora,
        )
        if protocol.workflow_state == "CONCLUIDO":
            generate_protocol_snapshot(db, protocol, actor=user, gatilho="encerrado")
        ws_events.extend(result.ws_events)

    elif approval.acao == "notificacao_externa":
        protocol = db.get(Protocol, approval.protocol_id) if approval.protocol_id else None
        # Anti-SSRF: o servidor só chama o webhook configurado pelo administrador.
        # O campo "destino" do payload é apenas informativo (ex.: e-mail do cliente).
        destino_info = str(approval.payload.get("destino") or "").strip()[:200]
        webhook_url = (settings.ALERT_WEBHOOK_URL or "").strip()
        canal = str(approval.payload.get("canal") or "webhook")[:40]
        mensagem_ext = str(
            approval.payload.get("mensagem")
            or approval.motivo
            or f"Notificação externa do protocolo {approval.protocolo_numero}"
        )[:2000]
        webhook_payload = {
            "tipo": "notificacao_externa",
            "aprovacao_id": approval.id,
            "protocolo": approval.protocolo_numero,
            "canal": canal,
            "destino": destino_info,
            "mensagem": mensagem_ext,
            "aprovado_por": user["nome"],
            "timestamp": _utc_now_iso(),
        }
        webhook_ok = False
        if webhook_url:
            webhook_ok = dispatch_webhook(webhook_url, webhook_payload, settings.ALERT_WEBHOOK_SECRET)
        destino = destino_info

        if protocol:
            record_history(
                db,
                protocol,
                event="external_notification_sent",
                actor_id=user["id"],
                actor_nome=user["nome"],
                actor_role=user["papel"],
                trigger_type="approval",
                trigger_source=source,
                from_state=protocol.workflow_state,
                to_state=protocol.workflow_state,
                details={
                    "aprovacao_id": approval.id,
                    "canal": canal,
                    "destino": destino or "interno",
                    "webhook_enviado": webhook_ok,
                },
                comentario=mensagem_ext,
                created_at=agora,
            )
        ws_events.append({
            "tipo": "notificacao_externa_enviada",
            "mensagem": (
                f"Notificação externa aprovada (#{approval.id}) e disparada"
                + (f" para o protocolo {approval.protocolo_numero}" if approval.protocolo_numero else "")
                + "."
            ),
            "aprovacao_id": approval.id,
            "protocolo": approval.protocolo_numero,
            "departamento": approval.departamento_chave,
            "departamentos": (
                list(protocol_departments(protocol))
                if protocol
                else ([approval.departamento_chave] if approval.departamento_chave else [])
            ),
            "criado_por_user_id": protocol.criado_por_user_id if protocol else None,
            "timestamp": _utc_now_iso(),
        })

    elif approval.acao == "alterar_configuracao":
        departamento = db.scalar(
            select(Department).where(
                Department.chave == approval.departamento_chave,
                Department.ativo.is_(True),
            )
        )
        if not departamento:
            raise HTTPException(404, "Departamento associado à configuração não encontrado.")
        if not ({"departamentos.update"} & set(user.get("permissoes") or [])):
            raise HTTPException(403, "Aprovar alterações de configuração exige departamentos.update.")
        config_payload = _sanitize_config_payload(approval.payload or {})
        if (_CONFIG_MASTER_ONLY_FIELDS & config_payload.keys()) and not is_master(user):
            raise HTTPException(
                403,
                "Somente usuários MASTER podem aprovar alterações cadastrais do departamento.",
            )
        if "sla_horas" in config_payload:
            departamento.sla_horas = config_payload["sla_horas"]
        if "auto_atribuicao" in config_payload and config_payload["auto_atribuicao"] is not None:
            departamento.auto_atribuicao = config_payload["auto_atribuicao"]
        for campo in ("nome", "icone", "ramal", "email", "horario", "descricao", "ativo"):
            if campo in config_payload:
                setattr(departamento, campo, config_payload[campo])
        ws_events.append({
            "tipo": "configuracao_atualizada",
            "mensagem": (
                f"Configuração do setor {departamento.nome} atualizada após aprovação #{approval.id}."
            ),
            "aprovacao_id": approval.id,
            "departamento": departamento.chave,
            "departamentos": [departamento.chave],
            "timestamp": _utc_now_iso(),
        })

    approval.status = "APROVADA"
    approval.aprovador_user_id = user["id"]
    approval.aprovador_nome = user["nome"]
    approval.decisao_comentario = body.comentario
    approval.decidido_em = agora
    approval.executado_em = agora
    db.commit()

    for ev in ws_events:
        background.add_task(manager.broadcast, ev)
    return approval


@router.post("/{approval_id}/rejeitar", response_model=AprovacaoOut)
def rejeitar(
    approval_id: int,
    background: BackgroundTasks,
    body: AprovacaoDecisaoIn = AprovacaoDecisaoIn(),
    db=Depends(get_db),
    user: dict = Depends(require_any_permission("aprovacoes.decide", "protocol:approve")),
):
    approval = db.get(ApprovalRequest, approval_id)
    if not approval:
        raise HTTPException(404, "Solicitação de aprovação não encontrada.")
    if approval.status != "PENDENTE":
        raise HTTPException(409, f"Esta solicitação já foi finalizada com status {approval.status}.")

    agora = utcnow()
    approval.status = "REJEITADA"
    approval.aprovador_user_id = user["id"]
    approval.aprovador_nome = user["nome"]
    approval.decisao_comentario = body.comentario
    approval.decidido_em = agora

    protocol = db.get(Protocol, approval.protocol_id) if approval.protocol_id else None
    if protocol:
        record_history(
            db,
            protocol,
            event="approval_rejected",
            actor_id=user["id"],
            actor_nome=user["nome"],
            actor_role=user["papel"],
            trigger_type="approval",
            trigger_source=f"approval:#{approval.id}",
            from_state=protocol.workflow_state,
            to_state=protocol.workflow_state,
            details={
                "aprovacao_id": approval.id,
                "acao": approval.acao,
                "comentario": body.comentario,
            },
            created_at=agora,
        )
    db.commit()

    background.add_task(manager.broadcast, {
        "tipo": "aprovacao_rejeitada",
        "mensagem": (
            f"Solicitação de aprovação #{approval.id} ({approval.acao}) foi rejeitada por {user['nome']}."
        ),
        "aprovacao_id": approval.id,
        "protocolo": approval.protocolo_numero,
        "departamento": approval.departamento_chave,
        "departamentos": (
            list(protocol_departments(protocol))
            if protocol
            else ([approval.departamento_chave] if approval.departamento_chave else [])
        ),
        "criado_por_user_id": protocol.criado_por_user_id if protocol else None,
        "timestamp": _utc_now_iso(),
    })
    return approval


@workflows_router.get("/regras")
def regras_workflow(_user: dict = Depends(require_permission("protocolos.read"))):
    return {
        "states": list(WORKFLOW_STATES),
        "transitions": {
            state: sorted(targets)
            for state, targets in WORKFLOW_TRANSITIONS.items()
        },
        "intents": INTENT_RULES,
        "sla": {
            "worker_enabled": settings.SLA_WORKER_ENABLED,
            "check_interval_seconds": settings.SLA_CHECK_INTERVAL_SECONDS,
            "warning_minutes": settings.SLA_WARNING_MINUTES,
            "stalled_protocol_hours": settings.STALLED_PROTOCOL_HOURS,
            "webhook_configured": bool(settings.ALERT_WEBHOOK_URL),
        },
    }


@workflows_router.post("/sla/verificar", response_model=SlaScanOut)
def verificar_slas_agora(
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("departamentos.update")),
):
    summary, ws_events = scan_deadlines_and_escalate(db)
    for ev in ws_events:
        background.add_task(manager.broadcast, ev)
    return summary
