"""Motor determinístico de máquina de estados, classificação de intenção e aprovações."""
from dataclasses import dataclass, field
import datetime as dt
import unicodedata
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import select

from ..core.time import utcnow
from ..db.models import ApprovalRequest, Department, Protocol, ProtocolHistory
from .access_service import protocol_departments
from .assignment_service import select_least_loaded_assignee
from .notification_service import notify_department, notify_users
from .sla_service import compute_department_sla_due_at, extend_sla_due_at, load_active_holidays

SLA_PAUSED_STATES = frozenset({"AGUARDANDO_DADO", "BLOQUEADO"})

WORKFLOW_STATES = (
    "ABERTO",
    "AGUARDANDO_DADO",
    "EM_EXECUCAO",
    "BLOQUEADO",
    "CONCLUIDO",
)

WORKFLOW_TRANSITIONS: dict[str, set[str]] = {
    "ABERTO": {"AGUARDANDO_DADO", "EM_EXECUCAO", "BLOQUEADO", "CONCLUIDO"},
    "AGUARDANDO_DADO": {"EM_EXECUCAO", "BLOQUEADO", "CONCLUIDO"},
    "EM_EXECUCAO": {"AGUARDANDO_DADO", "BLOQUEADO", "CONCLUIDO"},
    "BLOQUEADO": {"ABERTO", "AGUARDANDO_DADO", "EM_EXECUCAO"},
    "CONCLUIDO": set(),
}

WORKFLOW_STATE_TO_STATUS: dict[str, str] = {
    "ABERTO": "Aberto",
    "AGUARDANDO_DADO": "Em andamento",
    "EM_EXECUCAO": "Em andamento",
    "BLOQUEADO": "Em andamento",
    "CONCLUIDO": "Resolvido",
}

STATUS_TO_WORKFLOW_STATE: dict[str, str] = {
    "Aberto": "ABERTO",
    "Em andamento": "EM_EXECUCAO",
    "Resolvido": "CONCLUIDO",
    "Cancelado": "CONCLUIDO",
}

INTENT_RULES: dict[str, dict[str, str]] = {
    "iniciar_atendimento": {
        "type": "transition",
        "target_state": "EM_EXECUCAO",
        "label": "Iniciar execução do protocolo",
    },
    "solicitar_dados": {
        "type": "transition",
        "target_state": "AGUARDANDO_DADO",
        "label": "Aguardar dados ou documentação adicional",
    },
    "fornecer_dados": {
        "type": "transition",
        "target_state": "EM_EXECUCAO",
        "label": "Retomar execução após recebimento de dados",
    },
    "bloquear": {
        "type": "transition",
        "target_state": "BLOQUEADO",
        "label": "Bloquear protocolo por impedimento",
    },
    "desbloquear": {
        "type": "transition",
        "target_state": "EM_EXECUCAO",
        "label": "Desbloquear e retomar execução",
    },
    "reabrir": {
        "type": "transition",
        "target_state": "ABERTO",
        "label": "Retornar protocolo desbloqueado para ABERTO",
    },
    "concluir": {
        "type": "transition",
        "target_state": "CONCLUIDO",
        "label": "Concluir protocolo",
    },
    "notificar_externo": {
        "type": "approval_action",
        "acao": "notificacao_externa",
        "label": "Disparar notificação externa (requer aprovação humana)",
    },
}

_INTENT_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("notificar_externo", ("notificar externo", "notificacao externa", "avisar cliente", "disparar webhook", "enviar email externo")),
    ("desbloquear", ("desbloquear", "remover bloqueio", "impedimento resolvido", "destravar")),
    ("bloquear", ("bloquear", "bloqueado", "impedimento", "travado", "suspender")),
    ("solicitar_dados", ("aguardando dado", "aguardar dados", "falta documento", "faltam dados", "pedir informacao", "solicitar dados")),
    ("fornecer_dados", ("dados enviados", "documento recebido", "informacao enviada", "fornecer dados", "enviei os dados")),
    ("concluir", ("concluir", "finalizar", "encerrar", "resolver", "resolvido", "concluido")),
    ("reabrir", ("reabrir", "voltar para aberto")),
    ("iniciar_atendimento", ("iniciar", "comecar", "em execucao", "executar", "assumir atendimento")),
)


@dataclass
class WorkflowExecutionResult:
    executed: bool
    protocol: Protocol
    approval: Optional[ApprovalRequest] = None
    ws_events: list[dict] = field(default_factory=list)
    message: str = ""


def _strip_accents(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text.casefold())
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def classify_intent_text(message: str) -> tuple[Optional[str], float]:
    cleaned = _strip_accents(message or "").strip()
    if not cleaned:
        return None, 0.0
    for intent_name, phrases in _INTENT_KEYWORDS:
        for phrase in phrases:
            if phrase in cleaned:
                return intent_name, 0.85
    return None, 0.0


def allowed_next_states(current_state: str) -> list[str]:
    allowed = WORKFLOW_TRANSITIONS.get(current_state, set())
    return [state for state in WORKFLOW_STATES if state in allowed]


def record_history(
    db,
    protocol: Protocol,
    *,
    event: str,
    actor_id: int,
    actor_nome: str,
    actor_role: str,
    trigger_type: str = "user",
    trigger_source: str | None = None,
    from_state: str | None = None,
    to_state: str | None = None,
    details: dict | None = None,
    comentario: str | None = None,
    created_at: dt.datetime | None = None,
) -> ProtocolHistory:
    entry = ProtocolHistory(
        protocol_id=protocol.id,
        numero=protocol.numero,
        event=event,
        details=details or {},
        comentario=comentario,
        actor_id=actor_id,
        actor_nome=actor_nome,
        actor_role=actor_role,
        trigger_type=trigger_type,
        trigger_source=trigger_source,
        from_state=from_state,
        to_state=to_state,
        created_at=created_at or utcnow(),
    )
    db.add(entry)
    return entry


def _utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def create_approval_request(
    db,
    *,
    acao: str,
    payload: dict,
    solicitante_user: dict,
    solicitante_tipo: str = "user",
    trigger_source: str | None = None,
    motivo: str | None = None,
    protocol: Protocol | None = None,
    departamento_chave: str | None = None,
) -> tuple[ApprovalRequest, dict]:
    if protocol is not None:
        existing = db.scalar(
            select(ApprovalRequest).where(
                ApprovalRequest.protocol_id == protocol.id,
                ApprovalRequest.acao == acao,
                ApprovalRequest.status == "PENDENTE",
            )
        )
        if existing:
            raise HTTPException(
                409,
                f"Já existe uma pendência de aprovação (#{existing.id}) para esta ação neste protocolo.",
            )

    agora = utcnow()
    approval = ApprovalRequest(
        acao=acao,
        status="PENDENTE",
        protocol_id=protocol.id if protocol else None,
        protocolo_numero=protocol.numero if protocol else None,
        departamento_chave=(
            departamento_chave
            or (protocol.departamento_chave if protocol else None)
        ),
        payload=payload,
        motivo=motivo,
        solicitante_tipo=solicitante_tipo,
        solicitante_user_id=solicitante_user.get("id"),
        solicitante_nome=solicitante_user.get("nome", "Sistema"),
        criado_em=agora,
    )
    db.add(approval)
    db.flush()

    if protocol is not None:
        record_history(
            db,
            protocol,
            event="approval_requested",
            actor_id=solicitante_user.get("id", 0),
            actor_nome=solicitante_user.get("nome", "Sistema"),
            actor_role=solicitante_user.get("papel", "sistema"),
            trigger_type=solicitante_tipo,
            trigger_source=trigger_source or f"{solicitante_tipo}:{solicitante_user.get('email', 'sistema')}",
            from_state=protocol.workflow_state,
            to_state=protocol.workflow_state,
            details={
                "aprovacao_id": approval.id,
                "acao": acao,
                "motivo": motivo,
            },
            created_at=agora,
        )

    ws_event = {
        "tipo": "aprovacao_pendente",
        "mensagem": (
            f"Aprovação #{approval.id} pendente ({acao})"
            + (f" no protocolo {protocol.numero}" if protocol else "")
            + "."
        ),
        "aprovacao_id": approval.id,
        "acao": acao,
        "protocolo": protocol.numero if protocol else None,
        "departamento": approval.departamento_chave,
        "departamentos": (
            list(protocol_departments(protocol))
            if protocol
            else ([approval.departamento_chave] if approval.departamento_chave else [])
        ),
        "criado_por_user_id": protocol.criado_por_user_id if protocol else None,
        "timestamp": _utc_now_iso(),
    }
    return approval, ws_event


def apply_workflow_transition(
    db,
    protocol: Protocol,
    target_state: str,
    *,
    actor: dict,
    trigger_type: str = "user",
    trigger_source: str | None = None,
    motivo: str | None = None,
    target_status_override: str | None = None,
    extra_details: dict | None = None,
    bypass_approval: bool = False,
) -> WorkflowExecutionResult:
    if target_state not in WORKFLOW_TRANSITIONS:
        raise HTTPException(422, f"Estado de workflow inválido: {target_state}.")

    current_state = protocol.workflow_state or STATUS_TO_WORKFLOW_STATE.get(protocol.status, "ABERTO")
    if target_state == current_state:
        return WorkflowExecutionResult(
            executed=True,
            protocol=protocol,
            message=f"Protocolo já está em {current_state}.",
        )

    if target_state not in WORKFLOW_TRANSITIONS.get(current_state, set()):
        raise HTTPException(
            409,
            f"Transição inválida na máquina de estados: {current_state} → {target_state}.",
        )

    source = trigger_source or f"{trigger_type}:{actor.get('email', actor.get('nome', 'sistema'))}"

    # Human-in-the-Loop: encerrar protocolo crítico exige aprovação humana.
    if target_state == "CONCLUIDO" and protocol.critico and not bypass_approval:
        approval, ws_event = create_approval_request(
            db,
            acao="encerrar_protocolo_critico",
            payload={
                "target_state": "CONCLUIDO",
                "target_status": target_status_override or "Resolvido",
                "motivo": motivo,
                **(extra_details or {}),
            },
            solicitante_user=actor,
            solicitante_tipo=trigger_type,
            trigger_source=source,
            motivo=motivo or "Encerramento de protocolo crítico requer aprovação humana.",
            protocol=protocol,
        )
        return WorkflowExecutionResult(
            executed=False,
            protocol=protocol,
            approval=approval,
            ws_events=[ws_event],
            message=(
                f"Protocolo crítico {protocol.numero}: solicitação de encerramento "
                f"enviada para aprovação humana (#{approval.id})."
            ),
        )

    next_department = None
    next_status = target_status_override or WORKFLOW_STATE_TO_STATUS[target_state]
    if target_state == "CONCLUIDO" and next_status == "Resolvido" and protocol.departamento_proximo_chave:
        next_department = db.scalar(
            select(Department).where(
                Department.chave == protocol.departamento_proximo_chave,
                Department.ativo.is_(True),
            )
        )
        if not next_department:
            raise HTTPException(
                409,
                "O próximo setor está inativo; reative-o antes de concluir esta etapa.",
            )

    agora = utcnow()
    old_status = protocol.status
    protocol.atualizado_em = agora
    protocol.stalled_alert_sent_at = None

    if target_state in SLA_PAUSED_STATES:
        protocol.bloqueio_motivo = motivo
    else:
        protocol.bloqueio_motivo = None

    details = {
        "de": current_state,
        "para": target_state,
        "status_de": old_status,
        "status_para": next_status,
    }
    if motivo:
        details["motivo"] = motivo
    if extra_details:
        details.update(extra_details)

    entering_pause = target_state in SLA_PAUSED_STATES and current_state not in SLA_PAUSED_STATES
    leaving_pause = current_state in SLA_PAUSED_STATES and target_state not in SLA_PAUSED_STATES

    if entering_pause and protocol.sla_due_at is not None and protocol.sla_paused_at is None:
        protocol.sla_paused_at = agora
        details["sla_pausado"] = True
    elif leaving_pause and protocol.sla_paused_at is not None:
        if target_state != "CONCLUIDO" and not next_department and protocol.sla_due_at is not None:
            dept = db.scalar(
                select(Department).where(Department.chave == protocol.departamento_chave)
            )
            holidays = load_active_holidays(db, tenant_key=protocol.tenant_key or "default")
            new_due, added_secs = extend_sla_due_at(
                protocol.sla_due_at,
                protocol.sla_paused_at,
                agora,
                horario=dept.horario if dept else None,
                holidays=holidays,
            )
            protocol.sla_due_at = new_due
            protocol.sla_paused_seconds = (protocol.sla_paused_seconds or 0) + added_secs
            if new_due > agora:
                protocol.sla_warning_sent_at = None
            details["sla_retomado"] = True
            details["sla_pausa_segundos"] = added_secs
        protocol.sla_paused_at = None

    if next_department:
        previous_dept = protocol.departamento_chave
        previous_responsible = protocol.responsavel_nome
        protocol.workflow_state = "ABERTO"
        protocol.status = "Aberto"
        protocol.departamento_anterior_chave = previous_dept
        protocol.departamento_chave = next_department.chave
        protocol.departamento_proximo_chave = None
        auto_assignee = (
            select_least_loaded_assignee(
                db,
                departamento_chave=next_department.chave,
                tenant_key=protocol.tenant_key or "default",
            )
            if next_department.auto_atribuicao
            else None
        )
        protocol.responsavel_user_id = auto_assignee.id if auto_assignee else None
        protocol.responsavel_nome = auto_assignee.nome if auto_assignee else None
        protocol.sla_horas = next_department.sla_horas
        protocol.sla_due_at = compute_department_sla_due_at(
            db,
            start_utc=agora,
            department=next_department,
            tenant_key=protocol.tenant_key or "default",
        )
        protocol.sla_paused_at = None
        protocol.sla_paused_seconds = 0
        protocol.sla_warning_sent_at = None
        protocol.sla_breached_sent_at = None
        protocol.escalonado_em = None
        protocol.resolvido_em = None
        protocol.cancelado_em = None

        record_history(
            db,
            protocol,
            event="workflow_transition",
            actor_id=actor.get("id", 0),
            actor_nome=actor.get("nome", "Sistema"),
            actor_role=actor.get("papel", "sistema"),
            trigger_type=trigger_type,
            trigger_source=source,
            from_state=current_state,
            to_state="CONCLUIDO",
            details=details,
            created_at=agora,
        )
        if previous_responsible:
            record_history(
                db,
                protocol,
                event="unassigned",
                actor_id=actor.get("id", 0),
                actor_nome=actor.get("nome", "Sistema"),
                actor_role=actor.get("papel", "sistema"),
                trigger_type=trigger_type,
                trigger_source=source,
                details={"de": previous_responsible},
                created_at=agora,
            )
        record_history(
            db,
            protocol,
            event="department_handoff",
            actor_id=actor.get("id", 0),
            actor_nome=actor.get("nome", "Sistema"),
            actor_role=actor.get("papel", "sistema"),
            trigger_type=trigger_type,
            trigger_source=source,
            from_state="CONCLUIDO",
            to_state="ABERTO",
            details={
                "de": previous_dept,
                "para": next_department.chave,
                "setor_nome": next_department.nome,
            },
            created_at=agora,
        )
        if auto_assignee:
            record_history(
                db,
                protocol,
                event="assigned",
                actor_id=0,
                actor_nome="Sistema (Auto-atribuição)",
                actor_role="sistema",
                trigger_type="worker",
                trigger_source="auto:least_load",
                details={
                    "para": auto_assignee.nome,
                    "motivo": "atribuição automática por menor carga",
                },
                created_at=agora,
            )
            notify_users(
                db,
                recipient_ids=[auto_assignee.id],
                tenant_key=protocol.tenant_key or "default",
                tipo="atribuido_voce",
                titulo=f"Protocolo atribuído automaticamente · {protocol.numero}",
                mensagem=(
                    f"Protocolo {protocol.numero} encaminhado para {next_department.nome} "
                    "e atribuído a você por menor carga."
                ),
                severidade="warning" if protocol.critico else "info",
                protocolo_numero=protocol.numero,
                departamento_chave=next_department.chave,
                created_at=agora,
            )
        notify_department(
            db,
            departamento_chave=next_department.chave,
            tenant_key=protocol.tenant_key or "default",
            tipo="chegou_setor",
            titulo=f"Chegou no seu setor · {protocol.numero}",
            mensagem=(
                f"Protocolo {protocol.numero}: etapa concluída e encaminhada "
                f"para {next_department.nome}."
            ),
            severidade="warning" if protocol.critico else "info",
            protocolo_numero=protocol.numero,
            exclude_user_id=actor.get("id"),
            created_at=agora,
        )
        ws_event = {
            "tipo": "encaminhamento",
            "mensagem": (
                f"Protocolo {protocol.numero}: etapa concluída e encaminhada "
                f"para {next_department.nome}."
            ),
            "protocolo": protocol.numero,
            "status": protocol.status,
            "workflow_state": protocol.workflow_state,
            "departamento": protocol.departamento_chave,
            "departamentos": list(protocol_departments(protocol)),
            "criado_por_user_id": protocol.criado_por_user_id,
            "timestamp": _utc_now_iso(),
        }
        return WorkflowExecutionResult(
            executed=True,
            protocol=protocol,
            ws_events=[ws_event],
            message=ws_event["mensagem"],
        )

    protocol.workflow_state = target_state
    protocol.status = next_status
    if target_state == "CONCLUIDO":
        if next_status == "Cancelado":
            protocol.cancelado_em = agora
            protocol.resolvido_em = None
        else:
            protocol.resolvido_em = agora
            protocol.cancelado_em = None
    else:
        protocol.resolvido_em = None
        protocol.cancelado_em = None

    record_history(
        db,
        protocol,
        event="workflow_transition",
        actor_id=actor.get("id", 0),
        actor_nome=actor.get("nome", "Sistema"),
        actor_role=actor.get("papel", "sistema"),
        trigger_type=trigger_type,
        trigger_source=source,
        from_state=current_state,
        to_state=target_state,
        details=details,
        created_at=agora,
    )

    ws_event = {
        "tipo": "protocolo_atualizado",
        "mensagem": f"Protocolo {protocol.numero}: estado {current_state} → {target_state}",
        "protocolo": protocol.numero,
        "status": protocol.status,
        "workflow_state": protocol.workflow_state,
        "departamento": protocol.departamento_chave,
        "departamentos": list(protocol_departments(protocol)),
        "criado_por_user_id": protocol.criado_por_user_id,
        "timestamp": _utc_now_iso(),
    }
    return WorkflowExecutionResult(
        executed=True,
        protocol=protocol,
        ws_events=[ws_event],
        message=ws_event["mensagem"],
    )
