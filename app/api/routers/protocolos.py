import datetime as dt
from typing import Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from fastapi.responses import JSONResponse

from ...core.security import ensure_human_user, require_any_permission, require_permission
from ...core.time import utcnow
from ...db.database import get_db
from ...schemas import (
    AprovacaoOut,
    ProtoCreate,
    ProtoUpdate,
    ProtocolPriority,
    ProtocoloAvaliacaoIn,
    ProtocoloComentarioIn,
    ProtocoloHistoricoOut,
    ProtocoloIntencaoIn,
    ProtocoloModeloIn,
    ProtocoloModeloOut,
    ProtocoloModeloUpdate,
    ProtocoloOut,
    ProtocoloTransicaoIn,
    Status,
    UsuarioPublicoOut,
    WorkflowExecucaoOut,
    WorkflowState,
)
from ...services import protocol_service
from ...services.attachments_service import build_attachment_response
from ...services.realtime_service import manager
from ...services.webhooks import dispatch_configured_webhook

router = APIRouter(prefix="/protocolos", tags=["Protocolos"])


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
    items, total = protocol_service.list_protocols(
        db,
        _user,
        departamento=departamento,
        status=status,
        workflow_state=workflow_state,
        prioridade=prioridade,
        responsavel_id=responsavel_id,
        modelo_id=modelo_id,
        criado_de=criado_de,
        criado_ate=criado_ate,
        critico=critico,
        arquivados=arquivados,
        priorizar_meu_setor=priorizar_meu_setor,
        meus=meus,
        atrasados=atrasados,
        ordenar=ordenar,
        q=q,
        limit=limit,
        offset=offset,
        now=utcnow(),
    )
    response.headers["X-Total-Count"] = str(total)
    return items


@router.get("/{numero}/mencionaveis", response_model=list[UsuarioPublicoOut])
def usuarios_mencionaveis(
    numero: str,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.read", "protocol:own", "protocol:queue")),
):
    protocolo = protocol_service.get_protocol_or_404(db, numero, _user)
    return protocol_service.get_mentionable_users(db, protocolo)


@router.get("/modelos", response_model=list[ProtocoloModeloOut])
def listar_modelos(
    departamento: Optional[str] = None,
    incluir_inativos: bool = False,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.read", "protocol:own", "protocol:queue")),
):
    return protocol_service.list_templates(
        db,
        _user,
        departamento=departamento,
        incluir_inativos=incluir_inativos,
    )


@router.post("/modelos", status_code=201, response_model=ProtocoloModeloOut)
def criar_modelo(
    body: ProtocoloModeloIn,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("departamentos.update")),
):
    return protocol_service.create_template(db, _user, body, now=utcnow())


@router.patch("/modelos/{modelo_id}", response_model=ProtocoloModeloOut)
def atualizar_modelo(
    modelo_id: int,
    body: ProtocoloModeloUpdate,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("departamentos.update")),
):
    return protocol_service.update_template(db, _user, modelo_id, body, now=utcnow())


@router.delete("/modelos/{modelo_id}")
def remover_modelo(
    modelo_id: int,
    db=Depends(get_db),
    _user: dict = Depends(require_permission("departamentos.update")),
):
    protocol_service.delete_template(db, _user, modelo_id)
    return {"mensagem": "Modelo removido."}


@router.get("/responsaveis-disponiveis", response_model=list[UsuarioPublicoOut])
def responsaveis_disponiveis(
    departamento: Optional[str] = None,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.update", "protocol:queue")),
):
    return protocol_service.list_available_assignees(db, _user, departamento=departamento)


@router.get("/{numero}", response_model=ProtocoloOut)
def buscar(
    numero: str,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.read", "protocol:own", "protocol:queue")),
):
    return protocol_service.get_protocol_or_404(db, numero, _user)


@router.post("", status_code=201, response_model=ProtocoloOut)
def criar(
    body: ProtoCreate,
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.create", "protocol:own")),
):
    protocol, ws_event, alert_payload = protocol_service.create_protocol(
        db, _user, body, now=utcnow()
    )
    background.add_task(manager.broadcast, ws_event)
    if alert_payload is not None:
        background.add_task(dispatch_configured_webhook, alert_payload)
    return protocol


@router.patch("/{numero}", response_model=ProtocoloOut)
def atualizar(
    numero: str,
    body: ProtoUpdate,
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.update", "protocol:queue")),
):
    outcome = protocol_service.update_protocol(db, _user, numero, body, now=utcnow())
    for ev in outcome.ws_events:
        background.add_task(manager.broadcast, ev)
    for payload in outcome.webhook_payloads:
        background.add_task(dispatch_configured_webhook, payload)
    if outcome.pending_approval is not None:
        return JSONResponse(
            status_code=202,
            content=WorkflowExecucaoOut(
                executado=False,
                mensagem=outcome.pending_message,
                protocolo=ProtocoloOut.model_validate(outcome.protocol),
                aprovacao_pendente=AprovacaoOut.model_validate(outcome.pending_approval),
            ).model_dump(mode="json"),
        )
    return outcome.protocol


@router.post("/{numero}/transicoes", response_model=WorkflowExecucaoOut)
def transicionar_estado(
    numero: str,
    body: ProtocoloTransicaoIn,
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.update", "protocol:queue")),
):
    result = protocol_service.transition_protocol(db, _user, numero, body)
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
    outcome = protocol_service.execute_protocol_intent(db, _user, numero, body)
    for ev in outcome.ws_events:
        background.add_task(manager.broadcast, ev)

    payload = WorkflowExecucaoOut(
        executado=outcome.executed,
        mensagem=outcome.mensagem,
        intencao_detectada=outcome.intencao_detectada,
        confianca=outcome.confianca,
        protocolo=ProtocoloOut.model_validate(outcome.protocolo),
        aprovacao_pendente=(
            AprovacaoOut.model_validate(outcome.aprovacao_pendente)
            if outcome.aprovacao_pendente
            else None
        ),
    )
    if not outcome.executed:
        return JSONResponse(status_code=202, content=payload.model_dump(mode="json"))
    return payload


@router.post("/{numero}/arquivar", response_model=ProtocoloOut)
def arquivar_protocolo(
    numero: str,
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.update", "protocol:queue")),
):
    protocol, ws_event = protocol_service.archive_protocol(db, _user, numero, now=utcnow())
    if ws_event:
        background.add_task(manager.broadcast, ws_event)
    return protocol


@router.post("/{numero}/desarquivar", response_model=ProtocoloOut)
def desarquivar_protocolo(
    numero: str,
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.update", "protocol:queue")),
):
    protocol, ws_event = protocol_service.unarchive_protocol(db, _user, numero, now=utcnow())
    if ws_event:
        background.add_task(manager.broadcast, ws_event)
    return protocol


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
    return protocol_service.list_protocol_history(
        db,
        _user,
        numero,
        limit=limit,
        offset=offset,
    )


@router.get("/{numero}/anexos/{anexo_id}")
def baixar_anexo(
    numero: str,
    anexo_id: int,
    download: bool = False,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.read", "protocol:own", "protocol:queue")),
):
    anexo = protocol_service.get_protocol_attachment(db, _user, numero, anexo_id)
    return build_attachment_response(
        anexo.conteudo,
        content_type=anexo.content_type,
        nome_arquivo=anexo.nome_arquivo,
        download=download,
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
    _user: dict = Depends(
        require_any_permission(
            "protocolos.comment",
            "protocolos.update",
            "protocol:queue",
            "protocol:own",
        )
    ),
):
    history_out, ws_event = protocol_service.add_protocol_comment(
        db, _user, numero, body, now=utcnow()
    )
    background.add_task(manager.broadcast, ws_event)
    return history_out


@router.post("/{numero}/avaliacao", response_model=ProtocoloOut)
def avaliar_protocolo(
    numero: str,
    body: ProtocoloAvaliacaoIn,
    background: BackgroundTasks,
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("protocolos.read", "protocol:own", "protocol:queue")),
):
    ensure_human_user(_user)
    protocol, ws_event = protocol_service.evaluate_protocol(
        db, _user, numero, body, now=utcnow()
    )
    background.add_task(manager.broadcast, ws_event)
    return protocol
