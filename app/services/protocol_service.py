"""Serviço de domínio de protocolos: consultas, modelos, criação, SLA, workflow, comentários e CSAT."""
from __future__ import annotations

from dataclasses import dataclass, field
import datetime as dt
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer

from ..core.config import settings
from ..core.rbac import is_admin_or_master
from ..core.time import utcnow
from ..db.models import (
    ApprovalRequest,
    Department,
    MentionNotification,
    Protocol,
    ProtocolAttachment,
    ProtocolHistory,
    ProtocolTemplate,
    User,
)
from ..schemas import (
    ProtoCreate,
    ProtoUpdate,
    ProtocoloAnexoOut,
    ProtocoloAvaliacaoIn,
    ProtocoloComentarioIn,
    ProtocoloHistoricoOut,
    ProtocoloIntencaoIn,
    ProtocoloModeloIn,
    ProtocoloModeloUpdate,
    ProtocoloTransicaoIn,
)
from .access_service import protocol_departments, protocol_filter
from .assignment_service import select_least_loaded_assignee
from .attachments_service import decode_protocol_attachment
from .memory import generate_protocol_snapshot
from .notification_service import notify_department, notify_users
from .sla_service import (
    calculate_sla_due_at,
    compute_department_sla_due_at,
    extend_sla_due_at,
    load_active_holidays,
)
from .webhooks import build_protocol_alert_payload
from .workflow_service import (
    INTENT_RULES,
    STATUS_TO_WORKFLOW_STATE,
    WorkflowExecutionResult,
    apply_workflow_transition,
    classify_intent_text,
    create_approval_request,
    record_history,
)

_TZ = ZoneInfo(settings.TIMEZONE)
_TRANSICOES_STATUS: dict[str, set[str]] = {
    "Aberto": {"Em andamento", "Resolvido", "Cancelado"},
    "Em andamento": {"Aberto", "Resolvido", "Cancelado"},
    "Resolvido": set(),
    "Cancelado": set(),
}


@dataclass
class ProtocolUpdateOutcome:
    protocol: Protocol
    ws_events: list[dict] = field(default_factory=list)
    webhook_payloads: list[dict] = field(default_factory=list)
    pending_approval: ApprovalRequest | None = None
    pending_message: str = ""


@dataclass
class ProtocolIntentOutcome:
    executed: bool
    mensagem: str
    intencao_detectada: str
    confianca: float | None
    protocolo: Protocol
    aprovacao_pendente: ApprovalRequest | None = None
    ws_events: list[dict] = field(default_factory=list)


def _agora_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _tenant(user: dict) -> str:
    return user.get("tenant_key") or "default"


def get_protocol_or_404(db, numero: str, user: dict) -> Protocol:
    protocol = db.scalar(
        select(Protocol).where(Protocol.numero == numero, *protocol_filter(user))
    )
    if not protocol:
        raise HTTPException(404, "Protocolo não encontrado.")
    return protocol


def record_protocol_history(
    db,
    protocolo: Protocol,
    usuario: dict,
    event: str,
    details: dict | None = None,
    comentario: str | None = None,
    *,
    trigger_type: str = "user",
    trigger_source: str | None = None,
    from_state: str | None = None,
    to_state: str | None = None,
    created_at: dt.datetime | None = None,
) -> ProtocolHistory:
    is_service = bool(usuario.get("is_service"))
    actor_id = usuario["id"] if usuario.get("id") is not None else 0
    effective_trigger_type = (
        "ia" if (is_service and trigger_type == "user") else trigger_type
    )
    default_source = (
        f"service:{usuario.get('service_name') or 'integracao'}"
        if is_service
        else f"user:{usuario.get('email', actor_id)}"
    )
    return record_history(
        db,
        protocolo,
        event=event,
        actor_id=actor_id,
        actor_nome=usuario["nome"],
        actor_role=usuario["papel"],
        trigger_type=effective_trigger_type,
        trigger_source=trigger_source or default_source,
        from_state=from_state,
        to_state=to_state,
        details=details,
        comentario=comentario,
        created_at=created_at,
    )


def get_mentionable_users(db, protocolo: Protocol) -> list[User]:
    departamentos = protocol_departments(protocolo)
    return list(db.scalars(
        select(User)
        .where(
            User.ativo.is_(True),
            User.tenant_key == (protocolo.tenant_key or "default"),
            or_(
                User.papel.in_(("admin", "master")),
                User.id == protocolo.criado_por_user_id,
                User.departamento_chave.in_(departamentos),
            ),
        )
        .order_by(User.nome, User.id)
    ))


def list_protocols(
    db,
    user: dict,
    *,
    departamento: Optional[str] = None,
    status: Optional[str] = None,
    workflow_state: Optional[str] = None,
    prioridade: Optional[str] = None,
    responsavel_id: Optional[int] = None,
    modelo_id: Optional[int] = None,
    criado_de: Optional[dt.date] = None,
    criado_ate: Optional[dt.date] = None,
    critico: Optional[bool] = None,
    arquivados: Literal["ativos", "arquivados", "todos"] = "ativos",
    priorizar_meu_setor: bool = True,
    meus: bool = False,
    atrasados: bool = False,
    ordenar: Literal["atualizacao", "sla"] = "atualizacao",
    q: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    now: Optional[dt.datetime] = None,
) -> tuple[list[Protocol], int]:
    conditions = []
    if arquivados == "ativos":
        conditions.append(Protocol.arquivado.is_(False))
    elif arquivados == "arquivados":
        conditions.append(Protocol.arquivado.is_(True))
    if departamento:
        conditions.append(or_(
            Protocol.departamento_origem_chave == departamento,
            Protocol.departamento_chave == departamento,
            Protocol.departamento_proximo_chave == departamento,
            Protocol.departamento_anterior_chave == departamento,
        ))
    if status:
        conditions.append(Protocol.status == status)
    if workflow_state:
        conditions.append(Protocol.workflow_state == workflow_state)
    if prioridade:
        conditions.append(Protocol.prioridade == prioridade)
    if responsavel_id is not None:
        if responsavel_id == 0:
            conditions.append(Protocol.responsavel_user_id.is_(None))
        else:
            conditions.append(Protocol.responsavel_user_id == responsavel_id)
    if modelo_id is not None:
        conditions.append(Protocol.modelo_id == modelo_id)
    if criado_de is not None:
        inicio_utc = (
            dt.datetime.combine(criado_de, dt.time.min, tzinfo=_TZ)
            .astimezone(dt.timezone.utc)
            .replace(tzinfo=None)
        )
        conditions.append(Protocol.criado_em >= inicio_utc)
    if criado_ate is not None:
        fim_exclusivo_utc = (
            dt.datetime.combine(criado_ate + dt.timedelta(days=1), dt.time.min, tzinfo=_TZ)
            .astimezone(dt.timezone.utc)
            .replace(tzinfo=None)
        )
        conditions.append(Protocol.criado_em < fim_exclusivo_utc)
    if critico is not None:
        conditions.append(Protocol.critico.is_(critico))
    if atrasados:
        agora = now or utcnow()
        conditions.extend((
            Protocol.status.notin_(("Resolvido", "Cancelado")),
            Protocol.sla_paused_at.is_(None),
            Protocol.sla_due_at.is_not(None),
            Protocol.sla_due_at < agora,
        ))
    if q and q.strip():
        termo = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{termo}%"
        conditions.append(or_(
            Protocol.descricao.ilike(pattern, escape="\\"),
            Protocol.numero.ilike(pattern, escape="\\"),
        ))
    conditions.extend(protocol_filter(user))
    if meus:
        if user.get("id") is None:
            conditions.append(Protocol.id < 0)
        else:
            conditions.append(Protocol.responsavel_user_id == user["id"])

    total = int(db.scalar(select(func.count()).select_from(Protocol).where(*conditions)) or 0)
    base_order = (
        (Protocol.sla_due_at.is_(None), Protocol.sla_due_at.asc(), Protocol.atualizado_em.desc(), Protocol.id.desc())
        if ordenar == "sla"
        else (Protocol.atualizado_em.desc(), Protocol.id.desc())
    )
    user_dept = user.get("departamento_chave")
    if priorizar_meu_setor and is_admin_or_master(user) and user_dept:
        dept_priority = case(
            (
                or_(
                    Protocol.departamento_chave == user_dept,
                    Protocol.departamento_origem_chave == user_dept,
                    Protocol.departamento_proximo_chave == user_dept,
                ),
                0,
            ),
            else_=1,
        )
        order = (dept_priority, *base_order)
    else:
        order = base_order

    statement = (
        select(Protocol)
        .where(*conditions)
        .order_by(*order)
        .offset(offset)
        .limit(limit)
    )
    return list(db.scalars(statement)), total


def list_templates(
    db,
    user: dict,
    *,
    departamento: Optional[str] = None,
    incluir_inativos: bool = False,
) -> list[ProtocolTemplate]:
    conditions = [ProtocolTemplate.tenant_key == _tenant(user)]
    if departamento:
        conditions.append(ProtocolTemplate.departamento_chave == departamento)
    if not (incluir_inativos and is_admin_or_master(user)):
        conditions.append(ProtocolTemplate.ativo.is_(True))
    return list(
        db.scalars(
            select(ProtocolTemplate)
            .where(*conditions)
            .order_by(ProtocolTemplate.departamento_chave.asc(), ProtocolTemplate.nome.asc())
        )
    )


def create_template(
    db,
    user: dict,
    body: ProtocoloModeloIn,
    *,
    now: Optional[dt.datetime] = None,
) -> ProtocolTemplate:
    tenant = _tenant(user)
    depto = db.scalar(
        select(Department).where(
            Department.chave == body.departamento_chave,
            Department.ativo.is_(True),
        )
    )
    if not depto:
        raise HTTPException(400, "Departamento inválido ou inativo.")

    keys = [c.key for c in body.campos]
    if len(set(keys)) != len(keys):
        raise HTTPException(400, "Os campos do modelo devem possuir chaves únicas.")

    agora = now or utcnow()
    modelo = ProtocolTemplate(
        tenant_key=tenant,
        departamento_chave=body.departamento_chave,
        nome=body.nome,
        descricao=body.descricao,
        prioridade=body.prioridade,
        sla_horas=body.sla_horas,
        campos=[c.model_dump() for c in body.campos],
        ativo=True,
        criado_em=agora,
        atualizado_em=agora,
    )
    db.add(modelo)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Já existe um modelo com esse nome para este setor.") from exc
    db.refresh(modelo)
    return modelo


def update_template(
    db,
    user: dict,
    modelo_id: int,
    body: ProtocoloModeloUpdate,
    *,
    now: Optional[dt.datetime] = None,
) -> ProtocolTemplate:
    modelo = db.scalar(
        select(ProtocolTemplate).where(
            ProtocolTemplate.id == modelo_id,
            ProtocolTemplate.tenant_key == _tenant(user),
        )
    )
    if not modelo:
        raise HTTPException(404, "Modelo de protocolo não encontrado.")

    fields = body.model_dump(exclude_unset=True)
    if "campos" in fields and fields["campos"] is not None:
        keys = [c["key"] for c in fields["campos"]]
        if len(set(keys)) != len(keys):
            raise HTTPException(400, "Os campos do modelo devem possuir chaves únicas.")
    for field_name, value in fields.items():
        if field_name == "ativo" and value is None:
            continue
        setattr(modelo, field_name, value)
    modelo.atualizado_em = now or utcnow()
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Já existe um modelo com esse nome para este setor.") from exc
    db.refresh(modelo)
    return modelo


def delete_template(db, user: dict, modelo_id: int) -> None:
    modelo = db.scalar(
        select(ProtocolTemplate).where(
            ProtocolTemplate.id == modelo_id,
            ProtocolTemplate.tenant_key == _tenant(user),
        )
    )
    if not modelo:
        raise HTTPException(404, "Modelo de protocolo não encontrado.")
    db.delete(modelo)
    db.commit()


def list_available_assignees(
    db,
    user: dict,
    *,
    departamento: Optional[str] = None,
) -> list[User]:
    conditions = [
        User.ativo.is_(True),
        User.tenant_key == _tenant(user),
    ]
    if departamento:
        if not is_admin_or_master(user) and (
            not user.get("departamento_chave")
            or departamento != user["departamento_chave"]
        ):
            raise HTTPException(403, "Você só pode consultar usuários do seu setor.")
        conditions.append(User.departamento_chave == departamento)
    elif not is_admin_or_master(user):
        user_dept = user.get("departamento_chave")
        if not user_dept:
            return []
        conditions.append(User.departamento_chave == user_dept)
    return list(db.scalars(select(User).where(*conditions).order_by(User.nome)))


def _apply_protocol_template(
    db,
    *,
    tenant: str,
    depto_destino: Department,
    body: ProtoCreate,
) -> tuple[ProtocolTemplate | None, dict | None, str, str, bool, int | None]:
    modelo: ProtocolTemplate | None = None
    dados_estruturados: dict | None = None
    descricao_final = (body.descricao or "").strip()
    prioridade_final = body.prioridade or "normal"
    critico_final = body.critico
    sla_horas_final = depto_destino.sla_horas

    if body.modelo_id is not None:
        modelo = db.scalar(
            select(ProtocolTemplate).where(
                ProtocolTemplate.id == body.modelo_id,
                ProtocolTemplate.tenant_key == tenant,
                ProtocolTemplate.ativo.is_(True),
            )
        )
        if not modelo:
            raise HTTPException(404, "Modelo de protocolo não encontrado ou inativo.")
        if modelo.departamento_chave != depto_destino.chave:
            raise HTTPException(
                400,
                "O modelo selecionado não pertence ao departamento de destino informado.",
            )
        raw_form = body.dados_formulario or {}
        cleaned_form: dict[str, str | int | float | bool | None] = {}
        faltando: list[str] = []
        resumo_linhas: list[str] = []
        for campo in modelo.campos or []:
            key = campo.get("key")
            label = campo.get("label") or key
            required = bool(campo.get("required"))
            options = campo.get("options") or []
            val = raw_form.get(key)
            if isinstance(val, str):
                val = val.strip()
            is_empty = val is None or val == ""
            if required and is_empty:
                faltando.append(label)
                continue
            if not is_empty:
                if campo.get("type") == "select" and options and str(val) not in options:
                    raise HTTPException(
                        422,
                        f"Valor inválido para o campo '{label}'.",
                    )
                cleaned_form[key] = val
                resumo_linhas.append(f"{label}: {val}")
        if faltando:
            raise HTTPException(
                422,
                f"Preencha os campos obrigatórios do modelo: {', '.join(faltando)}.",
            )
        dados_estruturados = cleaned_form or None
        prioridade_final = body.prioridade or modelo.prioridade or "normal"
        if prioridade_final == "critica":
            critico_final = True
        if modelo.sla_horas is not None:
            sla_horas_final = modelo.sla_horas
        if not descricao_final:
            descricao_final = (
                f"[{modelo.nome}]\n" + "\n".join(resumo_linhas)
                if resumo_linhas
                else modelo.nome
            )
    elif not descricao_final:
        raise HTTPException(422, "Informe a descrição da solicitação.")

    if prioridade_final == "critica":
        critico_final = True

    return (
        modelo,
        dados_estruturados,
        descricao_final,
        prioridade_final,
        critico_final,
        sla_horas_final,
    )


def create_protocol(
    db,
    user: dict,
    body: ProtoCreate,
    *,
    now: Optional[dt.datetime] = None,
) -> tuple[Protocol, dict, dict | None]:
    if is_admin_or_master(user):
        origem = body.departamento_origem_chave
        if not origem:
            raise HTTPException(400, "Selecione o departamento de origem.")
    elif user.get("is_service"):
        origem = body.departamento_origem_chave or user.get("departamento_chave")
        if not origem:
            raise HTTPException(400, "Selecione o departamento de origem.")
    elif user.get("papel") == "user":
        origem = user.get("departamento_chave") or body.departamento_origem_chave or "ouvidoria"
        if origem == body.departamento_chave:
            origem = "suporte" if body.departamento_chave != "suporte" else "ouvidoria"
    else:
        origem = user.get("departamento_chave")
        if not origem:
            raise HTTPException(403, "Seu usuário precisa pertencer a um departamento.")
        if body.departamento_origem_chave and body.departamento_origem_chave != origem:
            raise HTTPException(403, "A origem deve ser o departamento do seu usuário.")

    proximo = body.departamento_proximo_chave or None
    departamentos_solicitados = [origem, body.departamento_chave]
    if proximo:
        departamentos_solicitados.append(proximo)
    if len(set(departamentos_solicitados)) != len(departamentos_solicitados):
        raise HTTPException(
            400,
            "Origem, destino e próximo setor devem ser diferentes.",
        )
    departamentos = list(db.scalars(
        select(Department).where(
            Department.chave.in_(departamentos_solicitados),
            Department.ativo.is_(True),
        )
    ))
    departamentos_por_chave = {item.chave: item for item in departamentos}
    if len(departamentos_por_chave) != len(departamentos_solicitados):
        raise HTTPException(400, "Departamento de origem ou destino inválido/inativo.")
    depto_destino = departamentos_por_chave[body.departamento_chave]
    tenant = _tenant(user)

    (
        modelo,
        dados_estruturados,
        descricao_final,
        prioridade_final,
        critico_final,
        sla_horas_final,
    ) = _apply_protocol_template(
        db,
        tenant=tenant,
        depto_destino=depto_destino,
        body=body,
    )

    decoded_attachments = [
        decode_protocol_attachment(anexo)
        for anexo in body.anexos
    ]

    agora = now or utcnow()
    sla_due_at = None
    if sla_horas_final is not None:
        holidays = load_active_holidays(db, tenant_key=tenant)
        sla_due_at = calculate_sla_due_at(
            agora,
            sla_horas_final,
            horario=depto_destino.horario,
            holidays=holidays,
        )

    auto_assignee = (
        select_least_loaded_assignee(
            db,
            departamento_chave=depto_destino.chave,
            tenant_key=tenant,
        )
        if depto_destino.auto_atribuicao
        else None
    )

    p = Protocol(
        numero=None,
        tenant_key=tenant,
        departamento_origem_chave=origem,
        departamento_chave=body.departamento_chave,
        departamento_proximo_chave=proximo,
        criado_por_user_id=user["id"],
        criado_por_nome=user["nome"],
        responsavel_user_id=auto_assignee.id if auto_assignee else None,
        responsavel_nome=auto_assignee.nome if auto_assignee else None,
        descricao=descricao_final,
        status="Aberto",
        workflow_state="ABERTO",
        prioridade=prioridade_final,
        critico=critico_final,
        modelo_id=modelo.id if modelo else None,
        modelo_nome=modelo.nome if modelo else None,
        dados_formulario=dados_estruturados,
        criado_em=agora,
        atualizado_em=agora,
        sla_horas=sla_horas_final,
        sla_due_at=sla_due_at,
    )
    db.add(p)
    db.flush()
    p.numero = f"{dt.datetime.now(_TZ):%Y%m%d}-{p.id:04d}"
    created_details = {
        "status": "Aberto",
        "workflow_state": "ABERTO",
        "prioridade": prioridade_final,
        "critico": critico_final,
        "modelo": modelo.nome if modelo else None,
        "origem": origem,
        "destino": body.departamento_chave,
        "proximo": proximo,
    }
    if decoded_attachments:
        created_details["anexos"] = len(decoded_attachments)
    created_history = record_protocol_history(
        db,
        p,
        user,
        "created",
        created_details,
        to_state="ABERTO",
        created_at=agora,
    )
    if decoded_attachments:
        db.flush()
        for filename, ctype, data in decoded_attachments:
            db.add(ProtocolAttachment(
                protocol_id=p.id,
                history_id=created_history.id,
                nome_arquivo=filename,
                content_type=ctype,
                tamanho_bytes=len(data),
                conteudo=data,
                criado_por_user_id=user["id"],
                criado_em=agora,
            ))
    if auto_assignee:
        record_history(
            db,
            p,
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
            tenant_key=tenant,
            tipo="atribuido_voce",
            titulo=f"Protocolo atribuído automaticamente · {p.numero}",
            mensagem=(
                f"Nova solicitação {p.numero} para {depto_destino.nome} "
                "atribuída a você por menor carga."
            ),
            severidade="warning" if critico_final else "info",
            protocolo_numero=p.numero,
            departamento_chave=depto_destino.chave,
            exclude_user_id=user["id"],
            created_at=agora,
        )
    notify_department(
        db,
        departamento_chave=depto_destino.chave,
        tenant_key=tenant,
        tipo="chegou_setor",
        titulo=f"Chegou no seu setor · {p.numero}",
        mensagem=(
            f"Nova solicitação {p.numero}"
            + (f" ({modelo.nome})" if modelo else "")
            + f" de {departamentos_por_chave[origem].nome} para {depto_destino.nome}."
        ),
        severidade="warning" if critico_final else "info",
        protocolo_numero=p.numero,
        exclude_user_id=user["id"],
        created_at=agora,
    )
    db.commit()

    ws_event = {
        "tipo": "novo_protocolo",
        "mensagem": (
            f"Nova solicitação {p.numero}: {departamentos_por_chave[origem].nome} "
            f"→ {depto_destino.nome}"
            + (
                f" → {departamentos_por_chave[proximo].nome}"
                if proximo else ""
            )
        ),
        "protocolo": p.numero,
        "departamento": p.departamento_chave,
        "departamentos": list(protocol_departments(p)),
        "criado_por_user_id": p.criado_por_user_id,
        "timestamp": _agora_iso(),
    }
    alert_payload = None
    if p.critico and (not user.get("is_service") or settings.HERMES_WEBHOOK_ECHO_SELF):
        alert_payload = build_protocol_alert_payload(
            p,
            tipo="novo_protocolo_critico",
            severidade="critical",
            mensagem=(
                f"Protocolo crítico {p.numero} aberto por {user['nome']}: "
                f"{departamentos_por_chave[origem].nome} → {depto_destino.nome}"
                + (f" ({modelo.nome})" if modelo else "")
            ),
            origem_nome=departamentos_por_chave[origem].nome,
            destino_nome=depto_destino.nome,
            extra={
                "criado_por_servico": bool(user.get("is_service")),
                "proximo_departamento": proximo,
            },
        )
    return p, ws_event, alert_payload


def update_protocol(
    db,
    user: dict,
    numero: str,
    body: ProtoUpdate,
    *,
    now: Optional[dt.datetime] = None,
) -> ProtocolUpdateOutcome:
    p = get_protocol_or_404(db, numero, user)
    if (
        not is_admin_or_master(user)
        and p.departamento_chave != user.get("departamento_chave")
    ):
        raise HTTPException(403, "Somente o departamento de destino pode atualizar o protocolo.")
    campos = body.model_dump(exclude_unset=True)

    # Human-in-the-Loop: encerrar protocolo crítico exige aprovação humana.
    closing_critical = (
        p.critico
        and (
            campos.get("status") in {"Resolvido", "Cancelado"}
            or campos.get("workflow_state") == "CONCLUIDO"
        )
        and p.workflow_state != "CONCLUIDO"
    )
    if closing_critical:
        result = apply_workflow_transition(
            db,
            p,
            "CONCLUIDO",
            actor=user,
            trigger_type="user",
            motivo=campos.get("motivo"),
            target_status_override=campos.get("status") or "Resolvido",
        )
        db.commit()
        return ProtocolUpdateOutcome(
            protocol=result.protocol,
            ws_events=result.ws_events,
            pending_approval=result.approval,
            pending_message=result.message,
        )

    if campos.get("workflow_state") and not campos.get("status"):
        result = apply_workflow_transition(
            db,
            p,
            campos["workflow_state"],
            actor=user,
            trigger_type="user",
            motivo=campos.get("motivo"),
        )
        if result.executed:
            if result.protocol.workflow_state in {"AGUARDANDO_DADO", "BLOQUEADO"}:
                generate_protocol_snapshot(db, result.protocol, actor=user, gatilho="pausado")
            elif result.protocol.workflow_state == "CONCLUIDO":
                generate_protocol_snapshot(db, result.protocol, actor=user, gatilho="encerrado")
        db.commit()
        return ProtocolUpdateOutcome(protocol=result.protocol, ws_events=result.ws_events)

    atualizacao: dict = {}
    historicos: list[tuple[str, dict]] = []
    departamento_seguinte = None
    old_workflow_state = p.workflow_state
    agora_base = now or utcnow()

    if campos.get("status") and campos["status"] != p.status:
        if campos["status"] not in _TRANSICOES_STATUS.get(p.status, set()):
            raise HTTPException(
                409,
                f"Não é permitido alterar o status de {p.status} para {campos['status']}.",
            )
        atualizacao["status"] = campos["status"]
        atualizacao["workflow_state"] = STATUS_TO_WORKFLOW_STATE.get(
            campos["status"], p.workflow_state
        )
        historicos.append((
            "status_changed",
            {"de": p.status, "para": campos["status"]},
        ))
        if campos["status"] == "Resolvido" and p.departamento_proximo_chave:
            departamento_seguinte = db.scalar(
                select(Department).where(
                    Department.chave == p.departamento_proximo_chave,
                    Department.ativo.is_(True),
                )
            )
            if not departamento_seguinte:
                raise HTTPException(
                    409,
                    "O próximo setor está inativo; reative-o antes de concluir esta etapa.",
                )
    if campos.get("prioridade") is not None and campos["prioridade"] != p.prioridade:
        atualizacao["prioridade"] = campos["prioridade"]
        if campos["prioridade"] == "critica":
            atualizacao["critico"] = True
    if campos.get("critico") is not None and campos["critico"] != p.critico:
        atualizacao["critico"] = campos["critico"]
        historicos.append((
            "criticality_changed",
            {"de": p.critico, "para": campos["critico"]},
        ))
    if campos.get("arquivado") is not None and campos["arquivado"] != p.arquivado:
        is_closed = (
            p.status in {"Resolvido", "Cancelado"}
            or p.workflow_state == "CONCLUIDO"
            or atualizacao.get("status") in {"Resolvido", "Cancelado"}
            or atualizacao.get("workflow_state") == "CONCLUIDO"
        )
        if campos["arquivado"] and not is_closed:
            raise HTTPException(
                409,
                "Somente protocolos resolvidos ou encerrados podem ser arquivados.",
            )
        atualizacao["arquivado"] = campos["arquivado"]
        atualizacao["arquivado_em"] = agora_base if campos["arquivado"] else None
        historicos.append(("archived" if campos["arquivado"] else "unarchived", {}))
    if campos.get("descricao") and campos["descricao"] != p.descricao:
        atualizacao["descricao"] = campos["descricao"]
        historicos.append(("description_updated", {}))

    desassociar = (
        "responsavel_user_id" in campos
        and campos["responsavel_user_id"] is None
    )
    if "responsavel_user_id" in campos and not desassociar:
        responsavel = db.scalar(select(User).where(
            User.id == campos["responsavel_user_id"],
            User.ativo.is_(True),
            User.departamento_chave == p.departamento_chave,
        ))
        if not responsavel:
            raise HTTPException(400, "Responsável inválido, inativo ou de outro setor.")
        if responsavel.id != p.responsavel_user_id:
            atualizacao["responsavel_user_id"] = responsavel.id
            atualizacao["responsavel_nome"] = responsavel.nome
            historicos.append((
                "assigned",
                {
                    "de": p.responsavel_nome,
                    "para": responsavel.nome,
                },
            ))
    elif desassociar:
        if p.responsavel_user_id is not None:
            atualizacao["responsavel_user_id"] = None
            historicos.append((
                "unassigned",
                {"de": p.responsavel_nome},
            ))

    if departamento_seguinte:
        if (
            (p.responsavel_user_id or atualizacao.get("responsavel_user_id"))
            and not any(event == "unassigned" for event, _ in historicos)
        ):
            historicos.append((
                "unassigned",
                {"de": atualizacao.get("responsavel_nome", p.responsavel_nome)},
            ))
        handoff_assignee = (
            select_least_loaded_assignee(
                db,
                departamento_chave=departamento_seguinte.chave,
                tenant_key=p.tenant_key or "default",
            )
            if departamento_seguinte.auto_atribuicao
            else None
        )
        atualizacao.update({
            "status": "Aberto",
            "workflow_state": "ABERTO",
            "bloqueio_motivo": None,
            "departamento_anterior_chave": p.departamento_chave,
            "departamento_chave": departamento_seguinte.chave,
            "departamento_proximo_chave": None,
            "responsavel_user_id": handoff_assignee.id if handoff_assignee else None,
            "responsavel_nome": handoff_assignee.nome if handoff_assignee else None,
            "sla_horas": departamento_seguinte.sla_horas,
            "sla_paused_at": None,
            "sla_paused_seconds": 0,
            "sla_warning_sent_at": None,
            "sla_breached_sent_at": None,
            "escalonado_em": None,
        })
        historicos.append((
            "department_handoff",
            {
                "de": p.departamento_chave,
                "para": departamento_seguinte.chave,
                "setor_nome": departamento_seguinte.nome,
            },
        ))
        if handoff_assignee:
            historicos.append((
                "assigned",
                {
                    "para": handoff_assignee.nome,
                    "motivo": "atribuição automática por menor carga",
                },
            ))

    ws_events: list[dict] = []
    webhook_payloads: list[dict] = []
    if atualizacao:
        was_critico = bool(p.critico)
        agora = agora_base
        atualizacao["atualizado_em"] = agora
        atualizacao["stalled_alert_sent_at"] = None
        if "status" in atualizacao:
            atualizacao["resolvido_em"] = (
                agora
                if atualizacao["status"] == "Resolvido"
                and not departamento_seguinte
                else None
            )
            atualizacao["cancelado_em"] = (
                agora if atualizacao["status"] == "Cancelado" else None
            )
            if p.sla_paused_at is not None and not departamento_seguinte:
                if atualizacao["status"] not in {"Resolvido", "Cancelado"} and p.sla_due_at is not None:
                    dept_atual = db.scalar(
                        select(Department).where(Department.chave == p.departamento_chave)
                    )
                    holidays = load_active_holidays(db, tenant_key=p.tenant_key or "default")
                    new_due, added_secs = extend_sla_due_at(
                        p.sla_due_at,
                        p.sla_paused_at,
                        agora,
                        horario=dept_atual.horario if dept_atual else None,
                        holidays=holidays,
                    )
                    atualizacao["sla_due_at"] = new_due
                    atualizacao["sla_paused_seconds"] = (p.sla_paused_seconds or 0) + added_secs
                    if new_due > agora:
                        atualizacao["sla_warning_sent_at"] = None
                atualizacao["sla_paused_at"] = None
        if departamento_seguinte:
            atualizacao["sla_due_at"] = compute_department_sla_due_at(
                db,
                start_utc=agora,
                department=departamento_seguinte,
                tenant_key=p.tenant_key or "default",
            )
        if desassociar and "responsavel_user_id" in atualizacao:
            atualizacao["responsavel_nome"] = None
        for field_name, value in atualizacao.items():
            setattr(p, field_name, value)
        for event, details in historicos:
            record_protocol_history(
                db,
                p,
                user,
                event,
                details,
                from_state=old_workflow_state if event == "status_changed" else None,
                to_state=p.workflow_state if event == "status_changed" else None,
            )
        if p.workflow_state == "CONCLUIDO" and old_workflow_state != "CONCLUIDO":
            generate_protocol_snapshot(db, p, actor=user, gatilho="encerrado")

        if (
            not departamento_seguinte
            and "responsavel_user_id" in atualizacao
            and atualizacao["responsavel_user_id"] is not None
        ):
            notify_users(
                db,
                recipient_ids=[atualizacao["responsavel_user_id"]],
                tenant_key=p.tenant_key or "default",
                tipo="atribuido_voce",
                titulo=f"Protocolo atribuído a você · {p.numero}",
                mensagem=f"{user['nome']} atribuiu o protocolo {p.numero} para você.",
                severidade="warning" if p.critico else "info",
                protocolo_numero=p.numero,
                departamento_chave=p.departamento_chave,
                exclude_user_id=user["id"],
                created_at=agora,
            )
        if departamento_seguinte:
            notify_department(
                db,
                departamento_chave=departamento_seguinte.chave,
                tenant_key=p.tenant_key or "default",
                tipo="chegou_setor",
                titulo=f"Chegou no seu setor · {p.numero}",
                mensagem=(
                    f"Protocolo {p.numero} encaminhado para {departamento_seguinte.nome} "
                    f"por {user['nome']}."
                ),
                severidade="warning" if p.critico else "info",
                protocolo_numero=p.numero,
                exclude_user_id=user["id"],
                created_at=agora,
            )
        db.commit()

        partes_mensagem = []
        for evento, detalhes in historicos:
            if evento == "status_changed":
                partes_mensagem.append(
                    f"status {detalhes['de']} → {detalhes['para']}"
                )
            elif evento == "assigned":
                partes_mensagem.append(f"responsável atribuído: {detalhes['para']}")
            elif evento == "unassigned":
                partes_mensagem.append("responsável removido")
            elif evento == "description_updated":
                partes_mensagem.append("descrição atualizada")
            elif evento == "department_handoff":
                partes_mensagem.append(
                    f"encaminhado para {detalhes['setor_nome']}"
                )
        if partes_mensagem:
            ws_events.append({
                "tipo": (
                    "encaminhamento"
                    if departamento_seguinte
                    else "protocolo_atualizado"
                ),
                "mensagem": f"Protocolo {p.numero}: " + "; ".join(partes_mensagem),
                "protocolo": p.numero,
                "status": p.status,
                "departamento": p.departamento_chave,
                "departamentos": list(protocol_departments(p)),
                "criado_por_user_id": p.criado_por_user_id,
                "timestamp": _agora_iso(),
            })
        if not was_critico and p.critico:
            webhook_payloads.append(
                build_protocol_alert_payload(
                    p,
                    tipo="protocolo_promovido_critico",
                    severidade="critical",
                    mensagem=(
                        f"Protocolo {p.numero} foi promovido para CRÍTICO por {user['nome']} "
                        f"(setor: {p.departamento_chave})."
                    ),
                    extra={"atualizado_por": user["nome"]},
                )
            )

    return ProtocolUpdateOutcome(
        protocol=p,
        ws_events=ws_events,
        webhook_payloads=webhook_payloads,
    )


def transition_protocol(
    db,
    user: dict,
    numero: str,
    body: ProtocoloTransicaoIn,
) -> WorkflowExecutionResult:
    p = get_protocol_or_404(db, numero, user)
    if (
        not is_admin_or_master(user)
        and p.departamento_chave != user.get("departamento_chave")
    ):
        raise HTTPException(403, "Somente o departamento de destino pode transicionar o protocolo.")

    result = apply_workflow_transition(
        db,
        p,
        body.para_estado,
        actor=user,
        trigger_type=body.trigger_type,
        trigger_source=body.trigger_source,
        motivo=body.motivo,
    )
    if result.executed:
        if result.protocol.workflow_state in {"AGUARDANDO_DADO", "BLOQUEADO"}:
            generate_protocol_snapshot(db, result.protocol, actor=user, gatilho="pausado")
        elif result.protocol.workflow_state == "CONCLUIDO":
            generate_protocol_snapshot(db, result.protocol, actor=user, gatilho="encerrado")
    db.commit()
    return result


def execute_protocol_intent(
    db,
    user: dict,
    numero: str,
    body: ProtocoloIntencaoIn,
) -> ProtocolIntentOutcome:
    p = get_protocol_or_404(db, numero, user)
    if (
        not is_admin_or_master(user)
        and p.departamento_chave != user.get("departamento_chave")
    ):
        raise HTTPException(403, "Somente o departamento de destino pode executar ações neste protocolo.")

    intent_name = body.intencao.strip().lower() if body.intencao else None
    confianca = body.confianca
    if not intent_name:
        if not body.mensagem:
            raise HTTPException(400, "Informe 'intencao' ou 'mensagem' para classificação.")
        intent_name, detected_conf = classify_intent_text(body.mensagem)
        if not intent_name:
            raise HTTPException(
                400,
                "Não foi possível classificar a intenção a partir da mensagem informada.",
            )
        confianca = detected_conf if confianca is None else confianca

    rule = INTENT_RULES.get(intent_name)
    if not rule:
        raise HTTPException(
            400,
            f"Intenção desconhecida: '{intent_name}'. Intenções válidas: {', '.join(sorted(INTENT_RULES))}.",
        )

    source = (
        body.trigger_source
        or (f"{body.trigger_type}:{body.modelo}" if body.modelo else f"{body.trigger_type}:intent_engine")
    )

    if rule["type"] == "approval_action":
        approval, ws_event = create_approval_request(
            db,
            acao=rule["acao"],
            payload={
                "intencao": intent_name,
                "confianca": confianca,
                "mensagem": body.mensagem or body.motivo or "",
                **body.dados,
            },
            solicitante_user=user,
            solicitante_tipo=body.trigger_type,
            trigger_source=source,
            motivo=body.motivo or f"Ação sensível solicitada via intenção '{intent_name}'.",
            protocol=p,
        )
        db.commit()
        return ProtocolIntentOutcome(
            executed=False,
            mensagem=f"Ação sensível '{rule['acao']}' enviada para aprovação humana (#{approval.id}).",
            intencao_detectada=intent_name,
            confianca=confianca,
            protocolo=p,
            aprovacao_pendente=approval,
            ws_events=[ws_event],
        )

    extra = {"intencao": intent_name}
    if confianca is not None:
        extra["confianca"] = confianca
    if body.modelo:
        extra["modelo"] = body.modelo

    result = apply_workflow_transition(
        db,
        p,
        rule["target_state"],
        actor=user,
        trigger_type=body.trigger_type,
        trigger_source=source,
        motivo=body.motivo or body.mensagem,
        extra_details=extra,
    )
    if result.executed:
        if result.protocol.workflow_state in {"AGUARDANDO_DADO", "BLOQUEADO"}:
            generate_protocol_snapshot(db, result.protocol, actor=user, gatilho="pausado")
        elif result.protocol.workflow_state == "CONCLUIDO":
            generate_protocol_snapshot(db, result.protocol, actor=user, gatilho="encerrado")
    db.commit()

    return ProtocolIntentOutcome(
        executed=result.executed,
        mensagem=result.message,
        intencao_detectada=intent_name,
        confianca=confianca,
        protocolo=result.protocol,
        aprovacao_pendente=result.approval,
        ws_events=result.ws_events,
    )


def archive_protocol(
    db,
    user: dict,
    numero: str,
    *,
    now: Optional[dt.datetime] = None,
) -> tuple[Protocol, dict | None]:
    p = get_protocol_or_404(db, numero, user)
    if (
        not is_admin_or_master(user)
        and p.departamento_chave != user.get("departamento_chave")
    ):
        raise HTTPException(403, "Somente o departamento de destino ou administrador pode arquivar.")
    if p.status not in {"Resolvido", "Cancelado"} and p.workflow_state != "CONCLUIDO":
        raise HTTPException(
            409,
            "Somente protocolos resolvidos ou encerrados podem ser arquivados.",
        )
    ws_event = None
    if not p.arquivado:
        agora = now or utcnow()
        p.arquivado = True
        p.arquivado_em = agora
        p.atualizado_em = agora
        record_protocol_history(db, p, user, "archived", {"status": p.status})
        db.commit()
        ws_event = {
            "tipo": "protocolo_atualizado",
            "mensagem": f"Protocolo {p.numero} arquivado.",
            "protocolo": p.numero,
            "status": p.status,
            "departamento": p.departamento_chave,
            "departamentos": list(protocol_departments(p)),
            "criado_por_user_id": p.criado_por_user_id,
            "timestamp": _agora_iso(),
        }
    return p, ws_event


def unarchive_protocol(
    db,
    user: dict,
    numero: str,
    *,
    now: Optional[dt.datetime] = None,
) -> tuple[Protocol, dict | None]:
    p = get_protocol_or_404(db, numero, user)
    if (
        not is_admin_or_master(user)
        and p.departamento_chave != user.get("departamento_chave")
    ):
        raise HTTPException(403, "Somente o departamento de destino ou administrador pode desarquivar.")
    ws_event = None
    if p.arquivado:
        agora = now or utcnow()
        p.arquivado = False
        p.arquivado_em = None
        p.atualizado_em = agora
        record_protocol_history(db, p, user, "unarchived", {"status": p.status})
        db.commit()
        ws_event = {
            "tipo": "protocolo_atualizado",
            "mensagem": f"Protocolo {p.numero} restaurado do arquivo.",
            "protocolo": p.numero,
            "status": p.status,
            "departamento": p.departamento_chave,
            "departamentos": list(protocol_departments(p)),
            "criado_por_user_id": p.criado_por_user_id,
            "timestamp": _agora_iso(),
        }
    return p, ws_event


def list_protocol_history(
    db,
    user: dict,
    numero: str,
    *,
    limit: int = 100,
    offset: int = 0,
) -> list[ProtocoloHistoricoOut]:
    p = get_protocol_or_404(db, numero, user)
    entries = list(db.scalars(
        select(ProtocolHistory)
        .where(ProtocolHistory.protocol_id == p.id)
        .order_by(ProtocolHistory.created_at.desc(), ProtocolHistory.id.desc())
        .offset(offset)
        .limit(limit)
    ))
    anexos_por_historico: dict[int, list[ProtocoloAnexoOut]] = {}
    if entries:
        entry_ids = [entry.id for entry in entries]
        attachments = list(db.scalars(
            select(ProtocolAttachment)
            .options(defer(ProtocolAttachment.conteudo))
            .where(ProtocolAttachment.history_id.in_(entry_ids))
            .order_by(ProtocolAttachment.id.asc())
        ))
        for item in attachments:
            anexos_por_historico.setdefault(item.history_id, []).append(
                ProtocoloAnexoOut.model_validate(item)
            )
    result = []
    for entry in entries:
        out = ProtocoloHistoricoOut.model_validate(entry)
        out.anexos = anexos_por_historico.get(entry.id, [])
        result.append(out)
    return result


def get_protocol_attachment(
    db,
    user: dict,
    numero: str,
    anexo_id: int,
) -> ProtocolAttachment:
    p = get_protocol_or_404(db, numero, user)
    anexo = db.scalar(
        select(ProtocolAttachment).where(
            ProtocolAttachment.id == anexo_id,
            ProtocolAttachment.protocol_id == p.id,
        )
    )
    if not anexo:
        raise HTTPException(404, "Anexo não encontrado.")
    return anexo


def add_protocol_comment(
    db,
    user: dict,
    numero: str,
    body: ProtocoloComentarioIn,
    *,
    now: Optional[dt.datetime] = None,
) -> tuple[ProtocoloHistoricoOut, dict]:
    p = get_protocol_or_404(db, numero, user)
    comentario = body.comentario.strip()
    if not comentario and not body.anexos:
        raise HTTPException(422, "Informe um comentário ou anexe ao menos um arquivo.")

    decoded_attachments = [
        decode_protocol_attachment(anexo)
        for anexo in body.anexos
    ]

    usuarios_mencionaveis = {
        u.id: u for u in get_mentionable_users(db, p)
    }
    mencoes = [
        usuarios_mencionaveis[user_id]
        for user_id in body.mencoes_user_ids
        if user_id in usuarios_mencionaveis
    ]
    if len(mencoes) != len(body.mencoes_user_ids):
        raise HTTPException(400, "Uma ou mais menções não podem acessar este protocolo.")
    texto_comentario = comentario.casefold()
    if any(f"@{usuario.nome}".casefold() not in texto_comentario for usuario in mencoes):
        raise HTTPException(400, "O comentário precisa conter o nome de cada pessoa mencionada.")

    details = {"anexos": len(decoded_attachments)} if decoded_attachments else {}
    history = record_protocol_history(
        db,
        p,
        user,
        "comment",
        details=details,
        comentario=comentario or None,
        created_at=now,
    )
    db.flush()

    saved_attachments: list[ProtocolAttachment] = []
    for filename, ctype, data in decoded_attachments:
        att = ProtocolAttachment(
            protocol_id=p.id,
            history_id=history.id,
            nome_arquivo=filename,
            content_type=ctype,
            tamanho_bytes=len(data),
            conteudo=data,
            criado_por_user_id=user["id"],
            criado_em=history.created_at,
        )
        db.add(att)
        saved_attachments.append(att)

    for usuario in mencoes:
        db.add(MentionNotification(
            recipient_user_id=usuario.id,
            history_id=history.id,
            created_at=history.created_at,
        ))
    if mencoes:
        notify_users(
            db,
            recipient_ids=[u.id for u in mencoes],
            tenant_key=p.tenant_key or "default",
            tipo="nova_mencao",
            titulo=f"Você foi mencionado · {p.numero}",
            mensagem=f"{user['nome']} mencionou você no protocolo {p.numero}: {(comentario or '')[:180]}",
            severidade="success",
            protocolo_numero=p.numero,
            departamento_chave=p.departamento_chave,
            created_at=history.created_at,
        )
    db.commit()

    anexo_suffix = (
        f" ({len(saved_attachments)} anexo(s))"
        if saved_attachments else ""
    )
    ws_event = {
        "tipo": "comentario_interno",
        "mensagem": f"Novo comentário de {user['nome']} no protocolo {p.numero}{anexo_suffix}.",
        "protocolo": p.numero,
        "status": p.status,
        "departamentos": list(protocol_departments(p)),
        "criado_por_user_id": p.criado_por_user_id,
        "mencionados_user_ids": body.mencoes_user_ids,
        "ator_nome": user["nome"],
        "timestamp": _agora_iso(),
    }
    out = ProtocoloHistoricoOut.model_validate(history)
    out.anexos = [ProtocoloAnexoOut.model_validate(item) for item in saved_attachments]
    return out, ws_event


def evaluate_protocol(
    db,
    user: dict,
    numero: str,
    body: ProtocoloAvaliacaoIn,
    *,
    now: Optional[dt.datetime] = None,
) -> tuple[Protocol, dict]:
    p = get_protocol_or_404(db, numero, user)
    if p.status != "Resolvido" or p.workflow_state != "CONCLUIDO":
        raise HTTPException(409, "Somente protocolos resolvidos podem ser avaliados.")
    if p.criado_por_user_id is not None and p.criado_por_user_id != user["id"]:
        raise HTTPException(
            403,
            "Somente o solicitante que abriu o protocolo pode avaliar o atendimento.",
        )
    if p.csat_nota is not None:
        raise HTTPException(409, "Este protocolo já foi avaliado.")

    agora = now or utcnow()
    p.csat_nota = body.nota
    p.csat_comentario = body.comentario
    p.csat_avaliado_em = agora
    p.csat_avaliado_por_user_id = user["id"]

    record_protocol_history(
        db,
        p,
        user,
        "csat_submitted",
        details={"nota": body.nota},
        comentario=body.comentario,
    )
    if p.responsavel_user_id and p.responsavel_user_id != user["id"]:
        notify_users(
            db,
            recipient_ids=[p.responsavel_user_id],
            tenant_key=p.tenant_key or "default",
            tipo="csat_avaliacao",
            titulo=f"Avaliação CSAT {body.nota}/5 · {p.numero}",
            mensagem=(
                f"{user['nome']} avaliou o atendimento do protocolo {p.numero} "
                f"com nota {body.nota}/5"
                + (f": {body.comentario[:140]}" if body.comentario else ".")
            ),
            severidade="success" if body.nota >= 4 else "warning",
            protocolo_numero=p.numero,
            departamento_chave=p.departamento_chave,
            created_at=agora,
        )
    db.commit()

    ws_event = {
        "tipo": "protocolo_atualizado",
        "mensagem": f"Protocolo {p.numero} avaliado com nota {body.nota}/5.",
        "protocolo": p.numero,
        "status": p.status,
        "departamento": p.departamento_chave,
        "departamentos": list(protocol_departments(p)),
        "criado_por_user_id": p.criado_por_user_id,
        "timestamp": _agora_iso(),
    }
    return p, ws_event
