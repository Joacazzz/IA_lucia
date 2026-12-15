"""Geração de snapshots estruturados de protocolos e sessões por escopo."""
from typing import Optional

from sqlalchemy import select

from ...core.time import utcnow
from ...db.models import (
    ApprovalRequest,
    LongTermMemory,
    Protocol,
    ProtocolHistory,
    SessionSnapshot,
)
from ..workflow_service import allowed_next_states
from .embeddings import _normalize_text, compute_text_embedding
from .long_term import _user_tenant, validate_scope_access
from .short_term import short_term_memory


def _dedupe_preserve(items: list[str], limit: int = 12) -> list[str]:
    seen = set()
    result = []
    for raw in items:
        text = (raw or "").strip()
        if not text:
            continue
        key = text.casefold()
        if key not in seen:
            seen.add(key)
            result.append(text)
            if len(result) >= limit:
                break
    return result


def generate_protocol_snapshot(
    db,
    protocol: Protocol,
    *,
    actor: dict,
    gatilho: str,
    limpar_curto_prazo: bool = False,
    persist_long_term: bool = True,
) -> SessionSnapshot:
    """Gera snapshot estruturado (decisões, pendências, próximos passos) ao pausar/encerrar."""
    db.flush()
    tenant = protocol.tenant_key or _user_tenant(actor)
    history_entries = list(db.scalars(
        select(ProtocolHistory)
        .where(ProtocolHistory.protocol_id == protocol.id)
        .order_by(ProtocolHistory.created_at.asc(), ProtocolHistory.id.asc())
    ))
    pending_approvals = list(db.scalars(
        select(ApprovalRequest).where(
            ApprovalRequest.protocol_id == protocol.id,
            ApprovalRequest.status == "PENDENTE",
        )
    ))
    short_turns = short_term_memory.list_items(
        tenant_key=tenant,
        user_id=actor["id"],
        scope_type="protocolo",
        scope_id=protocol.numero,
    )
    existing_decisions = list(db.scalars(
        select(LongTermMemory).where(
            LongTermMemory.tenant_key == tenant,
            LongTermMemory.protocol_id == protocol.id,
            LongTermMemory.categoria == "decisao",
            LongTermMemory.ativo.is_(True),
        )
    ))

    decisoes: list[str] = []
    for mem in existing_decisions:
        decisoes.append(f"{mem.titulo}: {mem.conteudo}")

    for entry in history_entries:
        details = entry.details or {}
        if entry.event == "workflow_transition":
            motivo = f" ({details['motivo']})" if details.get("motivo") else ""
            decisoes.append(
                f"Estado {entry.from_state or details.get('de')} → "
                f"{entry.to_state or details.get('para')} por {entry.actor_nome}{motivo}."
            )
        elif entry.event == "status_changed":
            decisoes.append(
                f"Status {details.get('de')} → {details.get('para')} por {entry.actor_nome}."
            )
        elif entry.event == "approval_approved":
            decisoes.append(
                f"Aprovação #{details.get('aprovacao_id')} ({details.get('acao')}) concedida por {entry.actor_nome}."
            )
        elif entry.event == "department_handoff":
            decisoes.append(
                f"Encaminhado de {details.get('de')} para {details.get('para')}."
            )
        elif entry.event == "external_notification_sent":
            decisoes.append(
                f"Notificação externa enviada ({details.get('canal', 'webhook')}) após aprovação."
            )

    for turn in short_turns:
        lower = _normalize_text(turn["conteudo"])
        if any(kw in lower for kw in ("decid", "aprov", "definid", "acordad", "confirmad")):
            decisoes.append(f"Contexto da sessão: {turn['conteudo']}")

    pendencias: list[str] = []
    if protocol.workflow_state == "BLOQUEADO":
        pendencias.append(
            f"Protocolo bloqueado: {protocol.bloqueio_motivo or 'impedimento registrado sem detalhe adicional'}."
        )
    elif protocol.workflow_state == "AGUARDANDO_DADO":
        pendencias.append(
            f"Aguardando dados/documentos: {protocol.bloqueio_motivo or 'informações pendentes do solicitante'}."
        )
    for appr in pending_approvals:
        pendencias.append(
            f"Aprovação humana pendente #{appr.id}: {appr.acao}"
            + (f" ({appr.motivo})" if appr.motivo else ".")
        )
    if (
        protocol.sla_due_at is not None
        and protocol.workflow_state != "CONCLUIDO"
        and protocol.sla_due_at <= utcnow()
    ):
        pendencias.append("SLA ultrapassado — requer tratamento prioritário.")
    for turn in short_turns:
        lower = _normalize_text(turn["conteudo"])
        if any(kw in lower for kw in ("pendent", "falta", "aguard", "precisa", "bloqu")):
            pendencias.append(f"Pendência da sessão: {turn['conteudo']}")

    proximos_passos: list[str] = []
    if protocol.workflow_state == "CONCLUIDO":
        proximos_passos.append("Fluxo encerrado. Consultar histórico ou memórias consolidadas para auditoria.")
    else:
        if pending_approvals:
            proximos_passos.append("Aguardar decisão humana nas pendências em /aprovacoes.")
        if protocol.workflow_state == "AGUARDANDO_DADO":
            proximos_passos.append("Validar recebimento dos dados solicitados e transicionar para EM_EXECUCAO.")
        elif protocol.workflow_state == "BLOQUEADO":
            proximos_passos.append("Resolver impedimento registrado e desbloquear para EM_EXECUCAO ou ABERTO.")
        elif protocol.workflow_state == "ABERTO":
            proximos_passos.append("Atribuir responsável do setor e iniciar atendimento (EM_EXECUCAO).")
        else:
            proximos_passos.append("Concluir execução da etapa atual ou registrar dados pendentes.")
        if protocol.departamento_proximo_chave:
            proximos_passos.append(
                f"Ao concluir esta etapa, encaminhar automaticamente para o setor '{protocol.departamento_proximo_chave}'."
            )
        if protocol.critico:
            proximos_passos.append("Por ser protocolo crítico, o encerramento exigirá aprovação humana.")
        next_states = allowed_next_states(protocol.workflow_state)
        if next_states:
            proximos_passos.append(f"Transições válidas a partir de {protocol.workflow_state}: {', '.join(next_states)}.")

    decisoes = _dedupe_preserve(decisoes)
    pendencias = _dedupe_preserve(pendencias)
    proximos_passos = _dedupe_preserve(proximos_passos)

    resumo = (
        f"Snapshot ({gatilho}) do protocolo {protocol.numero} no estado {protocol.workflow_state} "
        f"(setor {protocol.departamento_chave}). "
        f"{len(decisoes)} decisão(ões), {len(pendencias)} pendência(s) e {len(proximos_passos)} próximo(s) passo(s)."
    )

    agora = utcnow()
    snapshot = SessionSnapshot(
        tenant_key=tenant,
        owner_user_id=actor.get("id"),
        departamento_chave=protocol.departamento_chave,
        scope_type="protocolo",
        scope_id=protocol.numero,
        protocol_id=protocol.id,
        protocolo_numero=protocol.numero,
        gatilho=gatilho,
        estado_workflow=protocol.workflow_state,
        resumo=resumo,
        decisoes=decisoes,
        pendencias=pendencias,
        proximos_passos=proximos_passos,
        total_eventos=len(history_entries) + len(short_turns),
        criado_em=agora,
    )
    db.add(snapshot)
    db.flush()

    if persist_long_term and actor.get("id"):
        summary_body = "\n".join([
            resumo,
            "Decisões: " + ("; ".join(decisoes) if decisoes else "Nenhuma"),
            "Pendências: " + ("; ".join(pendencias) if pendencias else "Nenhuma"),
            "Próximos passos: " + ("; ".join(proximos_passos) if proximos_passos else "Nenhum"),
        ])
        mem = LongTermMemory(
            tenant_key=tenant,
            owner_user_id=actor["id"],
            departamento_chave=protocol.departamento_chave,
            scope_type="protocolo",
            scope_id=protocol.numero,
            protocol_id=protocol.id,
            categoria="resumo",
            titulo=f"Snapshot {gatilho} · {protocol.numero} ({protocol.workflow_state})",
            conteudo=summary_body,
            metadata_json={"snapshot_id": snapshot.id, "gatilho": gatilho},
            embedding=compute_text_embedding(summary_body),
            ativo=True,
            criado_em=agora,
            atualizado_em=agora,
        )
        db.add(mem)

    if limpar_curto_prazo and actor.get("id"):
        short_term_memory.clear(
            tenant_key=tenant,
            user_id=actor["id"],
            scope_type="protocolo",
            scope_id=protocol.numero,
        )

    return snapshot


def generate_scoped_snapshot(
    db,
    *,
    user: dict,
    scope_type: str,
    scope_id: Optional[str] = None,
    gatilho: str = "manual",
    limpar_curto_prazo: bool = True,
) -> SessionSnapshot:
    """Gera snapshot estruturado para sessão de protocolo, departamento ou usuário."""
    normalized_id, dept_key, protocol = validate_scope_access(db, user, scope_type, scope_id)
    if protocol is not None:
        return generate_protocol_snapshot(
            db,
            protocol,
            actor=user,
            gatilho=gatilho,
            limpar_curto_prazo=limpar_curto_prazo,
            persist_long_term=True,
        )

    tenant = _user_tenant(user)
    turns = short_term_memory.list_items(
        tenant_key=tenant,
        user_id=user["id"],
        scope_type=scope_type,
        scope_id=normalized_id,
    )
    decisoes: list[str] = []
    pendencias: list[str] = []
    proximos_passos: list[str] = []

    for turn in turns:
        lower = _normalize_text(turn["conteudo"])
        if any(kw in lower for kw in ("decid", "aprov", "definid", "confirmad", "resolv")):
            decisoes.append(turn["conteudo"])
        elif any(kw in lower for kw in ("pendent", "falta", "aguard", "bloqu", "erro")):
            pendencias.append(turn["conteudo"])
        elif any(kw in lower for kw in ("proximo", "retomar", "enviar", "revisar", "agendar")):
            proximos_passos.append(turn["conteudo"])
        else:
            decisoes.append(turn["conteudo"])

    if not proximos_passos:
        proximos_passos.append(
            "Retomar contexto utilizando as decisões e pendências consolidadas neste snapshot."
        )

    decisoes = _dedupe_preserve(decisoes)
    pendencias = _dedupe_preserve(pendencias)
    proximos_passos = _dedupe_preserve(proximos_passos)
    resumo = (
        f"Snapshot ({gatilho}) do escopo {scope_type}:{normalized_id} — "
        f"{len(turns)} interação(ões) efêmera(s) consolidada(s)."
    )

    agora = utcnow()
    snapshot = SessionSnapshot(
        tenant_key=tenant,
        owner_user_id=user["id"],
        departamento_chave=dept_key,
        scope_type=scope_type,
        scope_id=normalized_id,
        protocol_id=None,
        protocolo_numero=None,
        gatilho=gatilho,
        estado_workflow=None,
        resumo=resumo,
        decisoes=decisoes,
        pendencias=pendencias,
        proximos_passos=proximos_passos,
        total_eventos=len(turns),
        criado_em=agora,
    )
    db.add(snapshot)
    db.flush()

    summary_body = "\n".join([
        resumo,
        "Decisões: " + ("; ".join(decisoes) if decisoes else "Nenhuma"),
        "Pendências: " + ("; ".join(pendencias) if pendencias else "Nenhuma"),
        "Próximos passos: " + ("; ".join(proximos_passos) if proximos_passos else "Nenhum"),
    ])
    db.add(LongTermMemory(
        tenant_key=tenant,
        owner_user_id=user["id"],
        departamento_chave=dept_key,
        scope_type=scope_type,
        scope_id=normalized_id,
        protocol_id=None,
        categoria="resumo",
        titulo=f"Snapshot {gatilho} · {scope_type}:{normalized_id}",
        conteudo=summary_body,
        metadata_json={"snapshot_id": snapshot.id, "gatilho": gatilho},
        embedding=compute_text_embedding(summary_body),
        ativo=True,
        criado_em=agora,
        atualizado_em=agora,
    ))

    if limpar_curto_prazo:
        short_term_memory.clear(
            tenant_key=tenant,
            user_id=user["id"],
            scope_type=scope_type,
            scope_id=normalized_id,
        )

    return snapshot
