import base64
import binascii
import datetime as dt
from pathlib import Path
import re
from typing import Literal, Optional
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer

from ...core.access import protocol_departments, protocol_filter
from ...core.assignment import select_least_loaded_assignee
from ...core.config import settings
from ...core.rbac import is_admin_or_master
from ...core.security import require_any_permission, require_permission
from ...core.sla import (
    calculate_sla_due_at,
    compute_department_sla_due_at,
    extend_sla_due_at,
    load_active_holidays,
)
from ...core.workflow import (
    INTENT_RULES,
    STATUS_TO_WORKFLOW_STATE,
    apply_workflow_transition,
    classify_intent_text,
    create_approval_request,
    record_history,
)
from ...db.database import get_db
from ...db.documents import utcnow
from ...db.models import (
    Department,
    MentionNotification,
    Protocol,
    ProtocolAttachment,
    ProtocolHistory,
    ProtocolTemplate,
    User,
)
from ...schemas import (
    AprovacaoOut,
    ProtoCreate,
    ProtocoloAnexoIn,
    ProtocoloAnexoOut,
    ProtocoloAvaliacaoIn,
    ProtocoloComentarioIn,
    ProtocoloHistoricoOut,
    ProtocoloIntencaoIn,
    ProtocoloModeloIn,
    ProtocoloModeloOut,
    ProtocoloModeloUpdate,
    ProtocoloOut,
    ProtocoloTransicaoIn,
    ProtocolPriority,
    ProtoUpdate,
    Status,
    UsuarioPublicoOut,
    WorkflowExecucaoOut,
    WorkflowState,
)
from ...services.memory import generate_protocol_snapshot
from ...services.notifications import notify_department, notify_users
from ...services.realtime import manager

router = APIRouter(prefix="/protocolos", tags=["Protocolos"])
_TZ = ZoneInfo(settings.TIMEZONE)
_TRANSICOES_STATUS = {
    "Aberto": {"Em andamento", "Resolvido", "Cancelado"},
    "Em andamento": {"Aberto", "Resolvido", "Cancelado"},
    "Resolvido": set(),
    "Cancelado": set(),
}
_ALLOWED_ATTACHMENT_TYPES = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
_MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024  # 5 MB por arquivo


def _sanitize_filename(raw_name: str, default_ext: str) -> str:
    name = Path((raw_name or "").replace("\\", "/")).name
    name = re.sub(r'[\x00-\x1f"\\/:*?<>|]+', "_", name).strip(". ")
    if not name:
        return f"anexo{default_ext}"
    return name[:200]


def _validate_magic_bytes(content_type: str, data: bytes) -> bool:
    if content_type == "application/pdf":
        return data.startswith(b"%PDF-")
    if content_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type in {"image/jpeg", "image/jpg"}:
        return data.startswith(b"\xff\xd8\xff")
    if content_type == "image/webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if content_type == "image/gif":
        return data.startswith((b"GIF87a", b"GIF89a"))
    return False


def _decode_and_validate_attachment(anexo: ProtocoloAnexoIn) -> tuple[str, str, bytes]:
    ctype = (anexo.content_type or "").split(";")[0].strip().lower()
    if ctype == "image/jpg":
        ctype = "image/jpeg"
    if ctype not in _ALLOWED_ATTACHMENT_TYPES:
        raise HTTPException(
            400,
            "Tipo de arquivo não permitido. Envie apenas PDF ou imagens (PNG, JPG, WebP, GIF).",
        )
    raw_b64 = anexo.conteudo_base64.strip()
    if "," in raw_b64 and raw_b64.lower().startswith("data:"):
        raw_b64 = raw_b64.split(",", 1)[1]
    try:
        data = base64.b64decode(raw_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(400, "Conteúdo do anexo inválido (base64 corrompido).") from exc
    if not data:
        raise HTTPException(400, "O arquivo anexado está vazio.")
    if len(data) > _MAX_ATTACHMENT_BYTES:
        raise HTTPException(400, "Cada anexo pode ter no máximo 5 MB.")
    if not _validate_magic_bytes(ctype, data):
        raise HTTPException(
            400,
            "O conteúdo do arquivo não corresponde a um PDF ou imagem válida.",
        )
    filename = _sanitize_filename(anexo.nome_arquivo, _ALLOWED_ATTACHMENT_TYPES[ctype])
    return filename, ctype, data


def _agora() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _registrar_historico(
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
) -> ProtocolHistory:
    return record_history(
        db,
        protocolo,
        event=event,
        actor_id=usuario["id"],
        actor_nome=usuario["nome"],
        actor_role=usuario["papel"],
        trigger_type=trigger_type,
        trigger_source=trigger_source or f"user:{usuario.get('email', usuario['id'])}",
        from_state=from_state,
        to_state=to_state,
        details=details,
        comentario=comentario,
    )


def _usuarios_mencionaveis(db, protocolo: Protocol) -> list[User]:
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


@router.get("", response_model=list[ProtocoloOut])
def listar(
    response: Response,
    departamento: Optional[str] = None,
    status: Optional[Status] = None,
    workflow_state: Optional[WorkflowState] = None,
    prioridade: Optional[ProtocolPriority] = None,
    responsavel_id: Optional[int] = Query(None, ge=0, description="ID do responsável (0 para sem atribuição)"),
    modelo_id: Optional[int] = Query(None, ge=1),
    criado_de: Optional[dt.date] = None,
    criado_ate: Optional[dt.date] = None,
    critico: Optional[bool] = None,
    arquivados: Literal["ativos", "arquivados", "todos"] = "ativos",
    priorizar_meu_setor: bool = True,
    meus: bool = False,
    atrasados: bool = False,
    ordenar: Literal["atualizacao", "sla"] = "atualizacao",
    q: Optional[str] = Query(None, max_length=100, description="Busca na descrição ou número"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.read", "protocol:own", "protocol:queue")),
):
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
        conditions.extend((
            Protocol.status.notin_(("Resolvido", "Cancelado")),
            Protocol.sla_paused_at.is_(None),
            Protocol.sla_due_at.is_not(None),
            Protocol.sla_due_at < utcnow(),
        ))
    if q and q.strip():
        termo = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{termo}%"
        conditions.append(or_(
            Protocol.descricao.ilike(pattern, escape="\\"),
            Protocol.numero.ilike(pattern, escape="\\"),
        ))
    conditions.extend(protocol_filter(_user))
    if meus:
        conditions.append(Protocol.responsavel_user_id == _user["id"])
    response.headers["X-Total-Count"] = str(
        db.scalar(select(func.count()).select_from(Protocol).where(*conditions))
    )
    base_order = (
        (Protocol.sla_due_at.is_(None), Protocol.sla_due_at.asc(), Protocol.atualizado_em.desc(), Protocol.id.desc())
        if ordenar == "sla"
        else (Protocol.atualizado_em.desc(), Protocol.id.desc())
    )
    user_dept = _user.get("departamento_chave")
    if priorizar_meu_setor and is_admin_or_master(_user) and user_dept:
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
    return list(db.scalars(statement))


@router.get("/{numero}/mencionaveis", response_model=list[UsuarioPublicoOut])
def usuarios_mencionaveis(
    numero: str,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.read", "protocol:own", "protocol:queue")),
):
    protocolo = db.scalar(
        select(Protocol).where(Protocol.numero == numero, *protocol_filter(_user))
    )
    if not protocolo:
        raise HTTPException(404, "Protocolo não encontrado.")
    return _usuarios_mencionaveis(db, protocolo)


@router.get("/modelos", response_model=list[ProtocoloModeloOut])
def listar_modelos(
    departamento: Optional[str] = None,
    incluir_inativos: bool = False,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.read", "protocol:own", "protocol:queue")),
):
    tenant = _user.get("tenant_key") or "default"
    conditions = [ProtocolTemplate.tenant_key == tenant]
    if departamento:
        conditions.append(ProtocolTemplate.departamento_chave == departamento)
    if not (incluir_inativos and is_admin_or_master(_user)):
        conditions.append(ProtocolTemplate.ativo.is_(True))
    return list(
        db.scalars(
            select(ProtocolTemplate)
            .where(*conditions)
            .order_by(ProtocolTemplate.departamento_chave.asc(), ProtocolTemplate.nome.asc())
        )
    )


@router.post("/modelos", status_code=201, response_model=ProtocoloModeloOut)
def criar_modelo(
    body: ProtocoloModeloIn,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("departamentos.update")),
):
    tenant = _user.get("tenant_key") or "default"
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

    agora = utcnow()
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


@router.patch("/modelos/{modelo_id}", response_model=ProtocoloModeloOut)
def atualizar_modelo(
    modelo_id: int,
    body: ProtocoloModeloUpdate,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("departamentos.update")),
):
    tenant = _user.get("tenant_key") or "default"
    modelo = db.scalar(
        select(ProtocolTemplate).where(
            ProtocolTemplate.id == modelo_id,
            ProtocolTemplate.tenant_key == tenant,
        )
    )
    if not modelo:
        raise HTTPException(404, "Modelo de protocolo não encontrado.")

    fields = body.model_dump(exclude_unset=True)
    if "campos" in fields and fields["campos"] is not None:
        keys = [c["key"] for c in fields["campos"]]
        if len(set(keys)) != len(keys):
            raise HTTPException(400, "Os campos do modelo devem possuir chaves únicas.")
    for field, value in fields.items():
        if field == "ativo" and value is None:
            continue
        setattr(modelo, field, value)
    modelo.atualizado_em = utcnow()
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Já existe um modelo com esse nome para este setor.") from exc
    db.refresh(modelo)
    return modelo


@router.delete("/modelos/{modelo_id}")
def remover_modelo(
    modelo_id: int,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("departamentos.update")),
):
    tenant = _user.get("tenant_key") or "default"
    modelo = db.scalar(
        select(ProtocolTemplate).where(
            ProtocolTemplate.id == modelo_id,
            ProtocolTemplate.tenant_key == tenant,
        )
    )
    if not modelo:
        raise HTTPException(404, "Modelo de protocolo não encontrado.")
    db.delete(modelo)
    db.commit()
    return {"mensagem": "Modelo removido."}


@router.get("/responsaveis-disponiveis", response_model=list[UsuarioPublicoOut])
def responsaveis_disponiveis(
    departamento: Optional[str] = None,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.update", "protocol:queue")),
):
    conditions = [
        User.ativo.is_(True),
        User.tenant_key == (_user.get("tenant_key") or "default"),
    ]
    if departamento:
        if not is_admin_or_master(_user) and (
            not _user.get("departamento_chave")
            or departamento != _user["departamento_chave"]
        ):
            raise HTTPException(403, "Você só pode consultar usuários do seu setor.")
        conditions.append(User.departamento_chave == departamento)
    elif not is_admin_or_master(_user):
        user_dept = _user.get("departamento_chave")
        if not user_dept:
            return []
        conditions.append(User.departamento_chave == user_dept)
    return list(db.scalars(select(User).where(*conditions).order_by(User.nome)))


@router.get("/{numero}", response_model=ProtocoloOut)
def buscar(
    numero: str,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.read", "protocol:own", "protocol:queue")),
):
    p = db.scalar(
        select(Protocol).where(Protocol.numero == numero, *protocol_filter(_user))
    )
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
    return p


@router.post("", status_code=201, response_model=ProtocoloOut)
def criar(
    body: ProtoCreate,
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.create", "protocol:own")),
):
    if is_admin_or_master(_user):
        origem = body.departamento_origem_chave
        if not origem:
            raise HTTPException(400, "Selecione o departamento de origem.")
    elif _user.get("papel") == "user":
        origem = _user.get("departamento_chave") or body.departamento_origem_chave or "ouvidoria"
        if origem == body.departamento_chave:
            origem = "suporte" if body.departamento_chave != "suporte" else "ouvidoria"
    else:
        origem = _user.get("departamento_chave")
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
    tenant = _user.get("tenant_key") or "default"

    # Aplica modelo de protocolo por setor (campos estruturados, prioridade e SLA útil)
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

    decoded_attachments = [
        _decode_and_validate_attachment(anexo)
        for anexo in body.anexos
    ]

    agora = utcnow()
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
        criado_por_user_id=_user["id"],
        criado_por_nome=_user["nome"],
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
    created_history = _registrar_historico(
        db,
        p,
        _user,
        "created",
        created_details,
        to_state="ABERTO",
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
                criado_por_user_id=_user["id"],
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
            exclude_user_id=_user["id"],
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
        exclude_user_id=_user["id"],
        created_at=agora,
    )
    db.commit()

    background.add_task(manager.broadcast, {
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
        "timestamp": _agora(),
    })
    return p


@router.patch("/{numero}", response_model=ProtocoloOut)
def atualizar(
    numero: str,
    body: ProtoUpdate,
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.update", "protocol:queue")),
):
    p = db.scalar(
        select(Protocol).where(Protocol.numero == numero, *protocol_filter(_user))
    )
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
    if (
        not is_admin_or_master(_user)
        and p.departamento_chave != _user.get("departamento_chave")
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
            actor=_user,
            trigger_type="user",
            motivo=campos.get("motivo"),
            target_status_override=campos.get("status") or "Resolvido",
        )
        db.commit()
        for ev in result.ws_events:
            background.add_task(manager.broadcast, ev)
        return JSONResponse(
            status_code=202,
            content=WorkflowExecucaoOut(
                executado=False,
                mensagem=result.message,
                protocolo=ProtocoloOut.model_validate(result.protocol),
                aprovacao_pendente=AprovacaoOut.model_validate(result.approval),
            ).model_dump(mode="json"),
        )

    if campos.get("workflow_state") and not campos.get("status"):
        result = apply_workflow_transition(
            db,
            p,
            campos["workflow_state"],
            actor=_user,
            trigger_type="user",
            motivo=campos.get("motivo"),
        )
        if result.executed:
            if result.protocol.workflow_state in {"AGUARDANDO_DADO", "BLOQUEADO"}:
                generate_protocol_snapshot(db, result.protocol, actor=_user, gatilho="pausado")
            elif result.protocol.workflow_state == "CONCLUIDO":
                generate_protocol_snapshot(db, result.protocol, actor=_user, gatilho="encerrado")
        db.commit()
        for ev in result.ws_events:
            background.add_task(manager.broadcast, ev)
        return result.protocol

    atualizacao = {}
    historicos = []
    departamento_seguinte = None
    old_workflow_state = p.workflow_state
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
        atualizacao["arquivado_em"] = utcnow() if campos["arquivado"] else None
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

    if atualizacao:
        agora = utcnow()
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
        for field, value in atualizacao.items():
            setattr(p, field, value)
        for event, details in historicos:
            _registrar_historico(
                db,
                p,
                _user,
                event,
                details,
                from_state=old_workflow_state if event == "status_changed" else None,
                to_state=p.workflow_state if event == "status_changed" else None,
            )
        if p.workflow_state == "CONCLUIDO" and old_workflow_state != "CONCLUIDO":
            generate_protocol_snapshot(db, p, actor=_user, gatilho="encerrado")
        # Notificações persistidas: atribuição direta e encaminhamento para outro setor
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
                mensagem=f"{_user['nome']} atribuiu o protocolo {p.numero} para você.",
                severidade="warning" if p.critico else "info",
                protocolo_numero=p.numero,
                departamento_chave=p.departamento_chave,
                exclude_user_id=_user["id"],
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
                    f"por {_user['nome']}."
                ),
                severidade="warning" if p.critico else "info",
                protocolo_numero=p.numero,
                exclude_user_id=_user["id"],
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
            background.add_task(manager.broadcast, {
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
                "timestamp": _agora(),
            })
    return p


@router.post("/{numero}/transicoes", response_model=WorkflowExecucaoOut)
def transicionar_estado(
    numero: str,
    body: ProtocoloTransicaoIn,
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.update", "protocol:queue")),
):
    p = db.scalar(
        select(Protocol).where(Protocol.numero == numero, *protocol_filter(_user))
    )
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
    if (
        not is_admin_or_master(_user)
        and p.departamento_chave != _user.get("departamento_chave")
    ):
        raise HTTPException(403, "Somente o departamento de destino pode transicionar o protocolo.")

    result = apply_workflow_transition(
        db,
        p,
        body.para_estado,
        actor=_user,
        trigger_type=body.trigger_type,
        trigger_source=body.trigger_source,
        motivo=body.motivo,
    )
    if result.executed:
        if result.protocol.workflow_state in {"AGUARDANDO_DADO", "BLOQUEADO"}:
            generate_protocol_snapshot(db, result.protocol, actor=_user, gatilho="pausado")
        elif result.protocol.workflow_state == "CONCLUIDO":
            generate_protocol_snapshot(db, result.protocol, actor=_user, gatilho="encerrado")
    db.commit()
    for ev in result.ws_events:
        background.add_task(manager.broadcast, ev)

    payload = WorkflowExecucaoOut(
        executado=result.executed,
        mensagem=result.message,
        protocolo=ProtocoloOut.model_validate(result.protocol),
        aprovacao_pendente=(
            AprovacaoOut.model_validate(result.approval) if result.approval else None
        ),
    )
    if not result.executed:
        return JSONResponse(status_code=202, content=payload.model_dump(mode="json"))
    return payload


@router.post("/{numero}/intencao", response_model=WorkflowExecucaoOut)
def executar_por_intencao(
    numero: str,
    body: ProtocoloIntencaoIn,
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.update", "protocol:queue")),
):
    p = db.scalar(
        select(Protocol).where(Protocol.numero == numero, *protocol_filter(_user))
    )
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
    if (
        not is_admin_or_master(_user)
        and p.departamento_chave != _user.get("departamento_chave")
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
            solicitante_user=_user,
            solicitante_tipo=body.trigger_type,
            trigger_source=source,
            motivo=body.motivo or f"Ação sensível solicitada via intenção '{intent_name}'.",
            protocol=p,
        )
        db.commit()
        background.add_task(manager.broadcast, ws_event)
        payload = WorkflowExecucaoOut(
            executado=False,
            mensagem=(
                f"Ação sensível '{rule['acao']}' enviada para aprovação humana (#{approval.id})."
            ),
            intencao_detectada=intent_name,
            confianca=confianca,
            protocolo=ProtocoloOut.model_validate(p),
            aprovacao_pendente=AprovacaoOut.model_validate(approval),
        )
        return JSONResponse(status_code=202, content=payload.model_dump(mode="json"))

    extra = {"intencao": intent_name}
    if confianca is not None:
        extra["confianca"] = confianca
    if body.modelo:
        extra["modelo"] = body.modelo

    result = apply_workflow_transition(
        db,
        p,
        rule["target_state"],
        actor=_user,
        trigger_type=body.trigger_type,
        trigger_source=source,
        motivo=body.motivo or body.mensagem,
        extra_details=extra,
    )
    if result.executed:
        if result.protocol.workflow_state in {"AGUARDANDO_DADO", "BLOQUEADO"}:
            generate_protocol_snapshot(db, result.protocol, actor=_user, gatilho="pausado")
        elif result.protocol.workflow_state == "CONCLUIDO":
            generate_protocol_snapshot(db, result.protocol, actor=_user, gatilho="encerrado")
    db.commit()
    for ev in result.ws_events:
        background.add_task(manager.broadcast, ev)

    payload = WorkflowExecucaoOut(
        executado=result.executed,
        mensagem=result.message,
        intencao_detectada=intent_name,
        confianca=confianca,
        protocolo=ProtocoloOut.model_validate(result.protocol),
        aprovacao_pendente=(
            AprovacaoOut.model_validate(result.approval) if result.approval else None
        ),
    )
    if not result.executed:
        return JSONResponse(status_code=202, content=payload.model_dump(mode="json"))
    return payload


@router.post("/{numero}/arquivar", response_model=ProtocoloOut)
def arquivar_protocolo(
    numero: str,
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.update", "protocol:queue")),
):
    p = db.scalar(
        select(Protocol).where(Protocol.numero == numero, *protocol_filter(_user))
    )
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
    if (
        not is_admin_or_master(_user)
        and p.departamento_chave != _user.get("departamento_chave")
    ):
        raise HTTPException(403, "Somente o departamento de destino ou administrador pode arquivar.")
    if p.status not in {"Resolvido", "Cancelado"} and p.workflow_state != "CONCLUIDO":
        raise HTTPException(
            409,
            "Somente protocolos resolvidos ou encerrados podem ser arquivados.",
        )
    if not p.arquivado:
        agora = utcnow()
        p.arquivado = True
        p.arquivado_em = agora
        p.atualizado_em = agora
        _registrar_historico(db, p, _user, "archived", {"status": p.status})
        db.commit()
        background.add_task(manager.broadcast, {
            "tipo": "protocolo_atualizado",
            "mensagem": f"Protocolo {p.numero} arquivado.",
            "protocolo": p.numero,
            "status": p.status,
            "departamento": p.departamento_chave,
            "departamentos": list(protocol_departments(p)),
            "criado_por_user_id": p.criado_por_user_id,
            "timestamp": _agora(),
        })
    return p


@router.post("/{numero}/desarquivar", response_model=ProtocoloOut)
def desarquivar_protocolo(
    numero: str,
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.update", "protocol:queue")),
):
    p = db.scalar(
        select(Protocol).where(Protocol.numero == numero, *protocol_filter(_user))
    )
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
    if (
        not is_admin_or_master(_user)
        and p.departamento_chave != _user.get("departamento_chave")
    ):
        raise HTTPException(403, "Somente o departamento de destino ou administrador pode desarquivar.")
    if p.arquivado:
        agora = utcnow()
        p.arquivado = False
        p.arquivado_em = None
        p.atualizado_em = agora
        _registrar_historico(db, p, _user, "unarchived", {"status": p.status})
        db.commit()
        background.add_task(manager.broadcast, {
            "tipo": "protocolo_atualizado",
            "mensagem": f"Protocolo {p.numero} restaurado do arquivo.",
            "protocolo": p.numero,
            "status": p.status,
            "departamento": p.departamento_chave,
            "departamentos": list(protocol_departments(p)),
            "criado_por_user_id": p.criado_por_user_id,
            "timestamp": _agora(),
        })
    return p


@router.get(
    "/{numero}/historico",
    response_model=list[ProtocoloHistoricoOut],
)
def historico(
    numero: str,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.read", "protocol:own", "protocol:queue")),
):
    p = db.scalar(
        select(Protocol).where(Protocol.numero == numero, *protocol_filter(_user))
    )
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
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


@router.get("/{numero}/anexos/{anexo_id}")
def baixar_anexo(
    numero: str,
    anexo_id: int,
    download: bool = False,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.read", "protocol:own", "protocol:queue")),
):
    p = db.scalar(
        select(Protocol).where(Protocol.numero == numero, *protocol_filter(_user))
    )
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
    anexo = db.scalar(
        select(ProtocolAttachment).where(
            ProtocolAttachment.id == anexo_id,
            ProtocolAttachment.protocol_id == p.id,
        )
    )
    if not anexo:
        raise HTTPException(404, "Anexo não encontrado.")
    disposition = "attachment" if download else "inline"
    safe_name = _sanitize_filename(anexo.nome_arquivo, "")
    ascii_name = (
        safe_name.encode("ascii", "ignore").decode("ascii").strip() or "anexo"
    )
    return Response(
        content=anexo.conteudo,
        media_type=anexo.content_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": (
                f'{disposition}; filename="{ascii_name}"; '
                f"filename*=UTF-8''{quote(safe_name, safe='')}"
            ),
            # Impede execução de scripts caso o arquivo seja aberto direto na origem da API.
            "Content-Security-Policy": "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; sandbox",
            "Cache-Control": "private, max-age=300",
        },
    )


@router.post(
    "/{numero}/comentarios",
    status_code=201,
    response_model=ProtocoloHistoricoOut,
)
def comentar(
    numero: str,
    body: ProtocoloComentarioIn,
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.update", "protocol:queue", "protocol:own")),
):
    p = db.scalar(
        select(Protocol).where(Protocol.numero == numero, *protocol_filter(_user))
    )
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
    comentario = body.comentario.strip()
    if not comentario and not body.anexos:
        raise HTTPException(422, "Informe um comentário ou anexe ao menos um arquivo.")

    decoded_attachments = [
        _decode_and_validate_attachment(anexo)
        for anexo in body.anexos
    ]

    usuarios_mencionaveis = {
        user.id: user for user in _usuarios_mencionaveis(db, p)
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
    history = _registrar_historico(
        db,
        p,
        _user,
        "comment",
        details=details,
        comentario=comentario or None,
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
            criado_por_user_id=_user["id"],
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
            mensagem=f"{_user['nome']} mencionou você no protocolo {p.numero}: {(comentario or '')[:180]}",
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
    background.add_task(manager.broadcast, {
        "tipo": "comentario_interno",
        "mensagem": f"Novo comentário de {_user['nome']} no protocolo {p.numero}{anexo_suffix}.",
        "protocolo": p.numero,
        "status": p.status,
        "departamentos": list(protocol_departments(p)),
        "criado_por_user_id": p.criado_por_user_id,
        "mencionados_user_ids": body.mencoes_user_ids,
        "ator_nome": _user["nome"],
        "timestamp": _agora(),
    })
    out = ProtocoloHistoricoOut.model_validate(history)
    out.anexos = [ProtocoloAnexoOut.model_validate(item) for item in saved_attachments]
    return out


@router.post("/{numero}/avaliacao", response_model=ProtocoloOut)
def avaliar_protocolo(
    numero: str,
    body: ProtocoloAvaliacaoIn,
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.read", "protocol:own", "protocol:queue")),
):
    p = db.scalar(
        select(Protocol).where(Protocol.numero == numero, *protocol_filter(_user))
    )
    if not p:
        raise HTTPException(404, "Protocolo não encontrado.")
    if p.status != "Resolvido" or p.workflow_state != "CONCLUIDO":
        raise HTTPException(409, "Somente protocolos resolvidos podem ser avaliados.")
    if p.criado_por_user_id is not None and p.criado_por_user_id != _user["id"]:
        raise HTTPException(
            403,
            "Somente o solicitante que abriu o protocolo pode avaliar o atendimento.",
        )
    if p.csat_nota is not None:
        raise HTTPException(409, "Este protocolo já foi avaliado.")

    agora = utcnow()
    p.csat_nota = body.nota
    p.csat_comentario = body.comentario
    p.csat_avaliado_em = agora
    p.csat_avaliado_por_user_id = _user["id"]

    _registrar_historico(
        db,
        p,
        _user,
        "csat_submitted",
        details={"nota": body.nota},
        comentario=body.comentario,
    )
    if p.responsavel_user_id and p.responsavel_user_id != _user["id"]:
        notify_users(
            db,
            recipient_ids=[p.responsavel_user_id],
            tenant_key=p.tenant_key or "default",
            tipo="csat_avaliacao",
            titulo=f"Avaliação CSAT {body.nota}/5 · {p.numero}",
            mensagem=(
                f"{_user['nome']} avaliou o atendimento do protocolo {p.numero} "
                f"com nota {body.nota}/5"
                + (f": {body.comentario[:140]}" if body.comentario else ".")
            ),
            severidade="success" if body.nota >= 4 else "warning",
            protocolo_numero=p.numero,
            departamento_chave=p.departamento_chave,
            created_at=agora,
        )
    db.commit()

    background.add_task(manager.broadcast, {
        "tipo": "protocolo_atualizado",
        "mensagem": f"Protocolo {p.numero} avaliado com nota {body.nota}/5.",
        "protocolo": p.numero,
        "status": p.status,
        "departamento": p.departamento_chave,
        "departamentos": list(protocol_departments(p)),
        "criado_por_user_id": p.criado_por_user_id,
        "timestamp": _agora(),
    })
    return p
