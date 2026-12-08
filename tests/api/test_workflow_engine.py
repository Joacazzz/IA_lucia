import datetime as dt

import pytest
from sqlalchemy import select

from app.db import database
from app.db.documents import utcnow
from app.db.models import Protocol, ProtocolHistory
from app.services.sla_worker import scan_deadlines_and_escalate


def _criar_protocolo(client, auth, *, desc="Workflow teste", critico=False, depto="rh", origem="suporte"):
    r = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": origem,
            "departamento_chave": depto,
            "descricao": desc,
            "critico": critico,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_state_machine_transicoes_validas_invalidas_e_historico_imutavel(client, auth):
    regras = client.get("/workflows/regras", headers=auth)
    assert regras.status_code == 200
    assert regras.json()["states"] == [
        "ABERTO",
        "AGUARDANDO_DADO",
        "EM_EXECUCAO",
        "BLOQUEADO",
        "CONCLUIDO",
    ]

    p = _criar_protocolo(client, auth, desc="Fluxo completo state machine")
    numero = p["numero"]
    assert p["workflow_state"] == "ABERTO"

    # ABERTO -> AGUARDANDO_DADO
    t1 = client.post(
        f"/protocolos/{numero}/transicoes",
        headers=auth,
        json={"para_estado": "AGUARDANDO_DADO", "motivo": "Aguardando comprovante"},
    )
    assert t1.status_code == 200, t1.text
    assert t1.json()["executado"] is True
    assert t1.json()["protocolo"]["workflow_state"] == "AGUARDANDO_DADO"
    assert t1.json()["protocolo"]["bloqueio_motivo"] == "Aguardando comprovante"

    # AGUARDANDO_DADO -> EM_EXECUCAO
    t2 = client.post(
        f"/protocolos/{numero}/transicoes",
        headers=auth,
        json={"para_estado": "EM_EXECUCAO"},
    )
    assert t2.status_code == 200
    assert t2.json()["protocolo"]["workflow_state"] == "EM_EXECUCAO"
    assert t2.json()["protocolo"]["bloqueio_motivo"] is None

    # EM_EXECUCAO -> BLOQUEADO
    t3 = client.post(
        f"/protocolos/{numero}/transicoes",
        headers=auth,
        json={"para_estado": "BLOQUEADO", "motivo": "Dependência externa"},
    )
    assert t3.status_code == 200
    assert t3.json()["protocolo"]["workflow_state"] == "BLOQUEADO"

    # Filtro por workflow_state
    filtrados = client.get("/protocolos?workflow_state=BLOQUEADO", headers=auth).json()
    assert numero in {item["numero"] for item in filtrados}

    # BLOQUEADO -> CONCLUIDO é proibido pela máquina de estados!
    invalido = client.post(
        f"/protocolos/{numero}/transicoes",
        headers=auth,
        json={"para_estado": "CONCLUIDO"},
    )
    assert invalido.status_code == 409

    # BLOQUEADO -> EM_EXECUCAO -> CONCLUIDO
    assert client.post(
        f"/protocolos/{numero}/transicoes",
        headers=auth,
        json={"para_estado": "EM_EXECUCAO"},
    ).status_code == 200
    t_final = client.post(
        f"/protocolos/{numero}/transicoes",
        headers=auth,
        json={"para_estado": "CONCLUIDO"},
    )
    assert t_final.status_code == 200
    assert t_final.json()["protocolo"]["workflow_state"] == "CONCLUIDO"
    assert t_final.json()["protocolo"]["status"] == "Resolvido"

    # CONCLUIDO é terminal e não aceita novas transições
    assert client.post(
        f"/protocolos/{numero}/transicoes",
        headers=auth,
        json={"para_estado": "ABERTO"},
    ).status_code == 409

    # Histórico registra quem/o quê disparou cada mudança (from_state -> to_state)
    historico = client.get(f"/protocolos/{numero}/historico", headers=auth).json()
    transicoes = [item for item in historico if item["event"] == "workflow_transition"]
    assert len(transicoes) == 5
    assert transicoes[0]["from_state"] == "EM_EXECUCAO"
    assert transicoes[0]["to_state"] == "CONCLUIDO"
    assert transicoes[0]["trigger_type"] == "user"
    assert transicoes[0]["trigger_source"].startswith("user:")

    # Histórico é imutável no nível do ORM (sem UPDATE ou DELETE)
    with database.SessionLocal() as db:
        entry = db.scalar(
            select(ProtocolHistory).where(ProtocolHistory.numero == numero).limit(1)
        )
        assert entry is not None
        entry.comentario = "tentativa de adulteração"
        with pytest.raises(ValueError, match="imutável"):
            db.commit()
        db.rollback()

        entry = db.scalar(
            select(ProtocolHistory).where(ProtocolHistory.numero == numero).limit(1)
        )
        db.delete(entry)
        with pytest.raises(ValueError, match="imutável"):
            db.commit()
        db.rollback()


def test_ia_classifica_intencao_e_fastapi_executa_regras_deterministicas(client, auth):
    p = _criar_protocolo(client, auth, desc="Execução via intenção de IA")
    numero = p["numero"]

    # IA envia intenção explícita classificada
    r1 = client.post(
        f"/protocolos/{numero}/intencao",
        headers=auth,
        json={
            "intencao": "solicitar_dados",
            "confianca": 0.95,
            "modelo": "gemini-classifier",
            "trigger_type": "ia",
            "motivo": "Faltam documentos do solicitante",
        },
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["executado"] is True
    assert r1.json()["intencao_detectada"] == "solicitar_dados"
    assert r1.json()["protocolo"]["workflow_state"] == "AGUARDANDO_DADO"

    # Classificação determinística a partir de texto livre
    r2 = client.post(
        f"/protocolos/{numero}/intencao",
        headers=auth,
        json={"mensagem": "Impedimento jurídico: bloquear atendimento"},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["intencao_detectada"] == "bloquear"
    assert r2.json()["protocolo"]["workflow_state"] == "BLOQUEADO"

    # IA NÃO pode burlar a máquina de estados (BLOQUEADO -> concluir deve falhar com 409)
    bloqueado_concluir = client.post(
        f"/protocolos/{numero}/intencao",
        headers=auth,
        json={"intencao": "concluir", "trigger_type": "ia"},
    )
    assert bloqueado_concluir.status_code == 409

    historico = client.get(f"/protocolos/{numero}/historico", headers=auth).json()
    ia_events = [item for item in historico if item["trigger_type"] == "ia"]
    assert len(ia_events) == 2
    assert any(item["trigger_source"] == "ia:gemini-classifier" for item in ia_events)


def test_worker_sla_deadlines_escalonamento_websocket_e_webhook(client, auth):
    p_warn = _criar_protocolo(client, auth, desc="Pré-alerta SLA")
    p_breach = _criar_protocolo(client, auth, desc="SLA estourado")
    p_stalled = _criar_protocolo(client, auth, desc="Protocolo parado há dias")

    agora = utcnow()
    with database.SessionLocal.begin() as db:
        obj_warn = db.get(Protocol, p_warn["id"])
        obj_warn.sla_due_at = agora + dt.timedelta(minutes=30)

        obj_breach = db.get(Protocol, p_breach["id"])
        obj_breach.sla_due_at = agora - dt.timedelta(minutes=25)

        obj_stalled = db.get(Protocol, p_stalled["id"])
        obj_stalled.atualizado_em = agora - dt.timedelta(hours=36)

    webhooks_recebidos = []

    def fake_webhook(url, payload, secret):
        webhooks_recebidos.append((url, payload, secret))
        return True

    with database.SessionLocal() as db:
        summary, events = scan_deadlines_and_escalate(
            db,
            now=agora,
            warning_minutes=60,
            stalled_hours=24,
            webhook_url="https://hooks.example.com/lucia",
            webhook_secret="segredo-teste",
            webhook_sender=fake_webhook,
        )

    assert summary["alertas_pre_sla"] >= 1
    assert summary["escalonamentos_sla"] >= 1
    assert summary["alertas_parados"] >= 1
    assert summary["webhooks_enviados"] == len(events)
    assert len(webhooks_recebidos) == len(events)
    assert all(url == "https://hooks.example.com/lucia" for url, _, _ in webhooks_recebidos)

    tipos = {ev["tipo"] for ev in events}
    assert {"sla_alerta", "sla_escalonado", "protocolo_parado"} <= tipos

    # Histórico registra que o disparo veio do worker agendado
    hist_warn = client.get(f"/protocolos/{p_warn['numero']}/historico", headers=auth).json()
    assert any(
        item["event"] == "sla_warning" and item["trigger_type"] == "worker"
        for item in hist_warn
    )

    # Protocolos escalonados têm timestamp gravado no banco
    breach_atual = client.get(f"/protocolos/{p_breach['numero']}", headers=auth).json()
    assert breach_atual["escalonado_em"] is not None
    assert breach_atual["sla_breached_sent_at"] is not None

    # Idempotência: segunda varredura no mesmo instante não duplica alertas para os mesmos protocolos
    with database.SessionLocal() as db:
        _, second_events = scan_deadlines_and_escalate(
            db,
            now=agora,
            warning_minutes=60,
            stalled_hours=24,
        )
    second_numbers = {ev["protocolo"] for ev in second_events}
    assert p_warn["numero"] not in second_numbers
    assert p_breach["numero"] not in second_numbers
    assert p_stalled["numero"] not in second_numbers

    # Endpoint HTTP dispara alertas em tempo real via WebSocket
    p_ws = _criar_protocolo(client, auth, desc="Alerta SLA via WebSocket")
    with database.SessionLocal.begin() as db:
        obj_ws = db.get(Protocol, p_ws["id"])
        obj_ws.sla_due_at = utcnow() + dt.timedelta(minutes=15)

    ticket = client.post("/auth/ws-ticket", headers=auth, json={}).json()["ticket"]
    with client.websocket_connect(f"/ws?ticket={ticket}") as ws:
        scan_resp = client.post("/workflows/sla/verificar", headers=auth, json={})
        assert scan_resp.status_code == 200, scan_resp.text
        assert scan_resp.json()["alertas_pre_sla"] >= 1
        evento = ws.receive_json()
        assert evento["tipo"] == "sla_alerta"
        assert evento["protocolo"] == p_ws["numero"]


def test_aprovacao_humana_para_acoes_sensiveis(client, auth):
    # Cria usuário atendente sem permissão aprovacoes.decide
    client.post(
        "/usuarios",
        headers=auth,
        json={
            "nome": "Operador RH",
            "email": "operador-hitl@example.com",
            "senha": "senha-segura-123",
            "papel": "atendente",
            "departamento_chave": "rh",
        },
    )
    tok = client.post(
        "/auth/login",
        json={"email": "operador-hitl@example.com", "password": "senha-segura-123"},
    ).json()["access_token"]
    operador = {"Authorization": f"Bearer {tok}"}

    # 1. Encerrar protocolo crítico gera pendência em vez de encerrar direto
    p_crit = _criar_protocolo(
        client,
        auth,
        desc="Encerramento crítico com HITL",
        critico=True,
        depto="rh",
        origem="suporte",
    )
    numero = p_crit["numero"]
    assert p_crit["critico"] is True

    tentativa = client.post(
        f"/protocolos/{numero}/transicoes",
        headers=operador,
        json={"para_estado": "CONCLUIDO", "motivo": "Concluído pela operação"},
    )
    assert tentativa.status_code == 202, tentativa.text
    body = tentativa.json()
    assert body["executado"] is False
    aprovacao_id = body["aprovacao_pendente"]["id"]
    assert body["aprovacao_pendente"]["acao"] == "encerrar_protocolo_critico"
    assert body["aprovacao_pendente"]["status"] == "PENDENTE"
    assert body["protocolo"]["workflow_state"] == "ABERTO"

    # Operador sem aprovacoes.decide não pode aprovar
    assert client.post(
        f"/aprovacoes/{aprovacao_id}/aprovar",
        headers=operador,
        json={"comentario": "Tentativa sem permissão"},
    ).status_code == 403

    # Aprovador humano aprova e executa o encerramento
    aprovado = client.post(
        f"/aprovacoes/{aprovacao_id}/aprovar",
        headers=auth,
        json={"comentario": "Revisado e autorizado"},
    )
    assert aprovado.status_code == 200, aprovado.text
    assert aprovado.json()["status"] == "APROVADA"
    assert aprovado.json()["executado_em"] is not None

    proto_final = client.get(f"/protocolos/{numero}", headers=auth).json()
    assert proto_final["workflow_state"] == "CONCLUIDO"
    assert proto_final["status"] == "Resolvido"

    hist = client.get(f"/protocolos/{numero}/historico", headers=auth).json()
    assert any(item["event"] == "approval_requested" for item in hist)
    assert any(
        item["event"] == "workflow_transition"
        and item["trigger_type"] == "approval"
        and item["to_state"] == "CONCLUIDO"
        for item in hist
    )

    # 2. Notificação externa via intenção gera pendência de aprovação
    p_ext = _criar_protocolo(client, auth, desc="Notificação externa sensível", depto="rh")
    notif_req = client.post(
        f"/protocolos/{p_ext['numero']}/intencao",
        headers=operador,
        json={
            "intencao": "notificar_externo",
            "mensagem": "Enviar aviso ao cliente externo",
            "trigger_type": "ia",
            "dados": {"canal": "email", "destino": "cliente@empresa.com"},
        },
    )
    assert notif_req.status_code == 202, notif_req.text
    notif_aprov_id = notif_req.json()["aprovacao_pendente"]["id"]
    assert notif_req.json()["aprovacao_pendente"]["acao"] == "notificacao_externa"

    notif_aprovada = client.post(
        f"/aprovacoes/{notif_aprov_id}/aprovar",
        headers=auth,
        json={"comentario": "Comunicação liberada"},
    )
    assert notif_aprovada.status_code == 200
    hist_ext = client.get(f"/protocolos/{p_ext['numero']}/historico", headers=auth).json()
    assert any(item["event"] == "external_notification_sent" for item in hist_ext)

    # 3. Alteração de configuração via aprovação (e teste de rejeição)
    cfg_req = client.patch(
        "/departamentos/juridico",
        headers=auth,
        json={
            "sla_horas": 12,
            "solicitar_aprovacao": True,
            "motivo": "Reduzir SLA do Jurídico",
        },
    )
    assert cfg_req.status_code == 202, cfg_req.text
    cfg_id = cfg_req.json()["aprovacao_pendente"]["id"]
    # Ainda não aplicou
    assert client.get("/departamentos/juridico", headers=auth).json()["sla_horas"] is None

    # Aprova e aplica
    assert client.post(f"/aprovacoes/{cfg_id}/aprovar", headers=auth, json={}).status_code == 200
    assert client.get("/departamentos/juridico", headers=auth).json()["sla_horas"] == 12

    # Rejeição não aplica alteração
    cfg_rej = client.patch(
        "/departamentos/juridico",
        headers=auth,
        json={"sla_horas": 99, "solicitar_aprovacao": True},
    )
    assert cfg_rej.status_code == 202
    rej_id = cfg_rej.json()["aprovacao_pendente"]["id"]
    assert client.post(
        f"/aprovacoes/{rej_id}/rejeitar",
        headers=auth,
        json={"comentario": "Prazo muito alto"},
    ).status_code == 200
    assert client.get("/departamentos/juridico", headers=auth).json()["sla_horas"] == 12

    # Limpa SLA para não afetar outros testes
    assert client.patch("/departamentos/juridico", headers=auth, json={"sla_horas": None}).status_code == 200


def test_arquivar_e_desarquivar_protocolos_encerrados(client, auth):
    p = _criar_protocolo(client, auth, desc="Teste de arquivamento")
    numero = p["numero"]

    # Não pode arquivar protocolo ainda aberto
    assert client.post(f"/protocolos/{numero}/arquivar", headers=auth, json={}).status_code == 409

    # Conclui o protocolo e arquiva
    assert client.post(
        f"/protocolos/{numero}/transicoes",
        headers=auth,
        json={"para_estado": "CONCLUIDO"},
    ).status_code == 200
    arquivado = client.post(f"/protocolos/{numero}/arquivar", headers=auth, json={})
    assert arquivado.status_code == 200, arquivado.text
    assert arquivado.json()["arquivado"] is True
    assert arquivado.json()["arquivado_em"] is not None

    # Some da listagem padrão (ativos), aparece em arquivados e em todos
    ativos = {item["numero"] for item in client.get("/protocolos?limit=200", headers=auth).json()}
    somente_arq = {
        item["numero"]
        for item in client.get("/protocolos?arquivados=arquivados&limit=200", headers=auth).json()
    }
    todos = {
        item["numero"]
        for item in client.get("/protocolos?arquivados=todos&limit=200", headers=auth).json()
    }
    assert numero not in ativos
    assert numero in somente_arq
    assert numero in todos

    # Restaura do arquivo
    restaurado = client.post(f"/protocolos/{numero}/desarquivar", headers=auth, json={})
    assert restaurado.status_code == 200
    assert restaurado.json()["arquivado"] is False
    ativos_depois = {item["numero"] for item in client.get("/protocolos?limit=200", headers=auth).json()}
    assert numero in ativos_depois


def test_admin_com_setor_prioriza_protocolos_do_proprio_setor(client, auth):
    # Cria admin pertencente ao setor 'compras'
    created = client.post(
        "/usuarios",
        headers=auth,
        json={
            "nome": "Admin Compras",
            "email": "admin-compras-prio@example.com",
            "senha": "senha-segura-123",
            "papel": "admin",
            "departamento_chave": "compras",
        },
    )
    assert created.status_code == 201, created.text
    tok = client.post(
        "/auth/login",
        json={"email": "admin-compras-prio@example.com", "password": "senha-segura-123"},
    ).json()["access_token"]
    admin_compras = {"Authorization": f"Bearer {tok}"}

    # Cria um protocolo mais antigo de 'compras' e depois um mais recente de outro setor
    p_compras = _criar_protocolo(
        client,
        auth,
        desc="Protocolo do setor do admin",
        origem="suporte",
        depto="compras",
    )
    p_outro = _criar_protocolo(
        client,
        auth,
        desc="Protocolo mais recente de outro setor",
        origem="rh",
        depto="financeiro",
    )

    lista = client.get("/protocolos?limit=200", headers=admin_compras).json()
    numeros = [item["numero"] for item in lista]
    assert p_compras["numero"] in numeros
    assert p_outro["numero"] in numeros
    assert numeros.index(p_compras["numero"]) < numeros.index(p_outro["numero"])

    # Todos os protocolos de 'compras' vêm antes dos protocolos de outros setores
    def is_compras(item):
        return "compras" in {
            item["departamento_chave"],
            item["departamento_origem_chave"],
            item.get("departamento_proximo_chave"),
        }

    flags = [is_compras(item) for item in lista]
    first_non_own = flags.index(False) if False in flags else len(flags)
    assert all(flags[:first_non_own])
    assert not any(flags[first_non_own:])


def test_anexos_pdf_e_imagem_em_comentarios_com_isolamento_e_validacao(client, auth):
    import base64

    p = _criar_protocolo(client, auth, desc="Protocolo com anexos", origem="suporte", depto="rh")
    numero = p["numero"]

    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
    png_bytes = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    )

    # Envia comentário com PDF + imagem PNG
    resp = client.post(
        f"/protocolos/{numero}/comentarios",
        headers=auth,
        json={
            "comentario": "Seguem comprovante em PDF e print.",
            "anexos": [
                {
                    "nome_arquivo": "comprovante.pdf",
                    "content_type": "application/pdf",
                    "conteudo_base64": base64.b64encode(pdf_bytes).decode(),
                },
                {
                    "nome_arquivo": "evidencia.png",
                    "content_type": "image/png",
                    "conteudo_base64": "data:image/png;base64," + base64.b64encode(png_bytes).decode(),
                },
            ],
        },
    )
    assert resp.status_code == 201, resp.text
    anexos = resp.json()["anexos"]
    assert len(anexos) == 2
    assert anexos[0]["nome_arquivo"] == "comprovante.pdf"
    assert anexos[0]["content_type"] == "application/pdf"
    assert anexos[0]["tamanho_bytes"] == len(pdf_bytes)
    assert anexos[1]["nome_arquivo"] == "evidencia.png"
    assert anexos[1]["content_type"] == "image/png"

    # Comentário somente com anexo (sem texto) também é aceito
    only_file = client.post(
        f"/protocolos/{numero}/comentarios",
        headers=auth,
        json={
            "comentario": "",
            "anexos": [
                {
                    "nome_arquivo": "somente-pdf.pdf",
                    "content_type": "application/pdf",
                    "conteudo_base64": base64.b64encode(pdf_bytes).decode(),
                },
            ],
        },
    )
    assert only_file.status_code == 201, only_file.text

    # Histórico lista metadados dos anexos sem conteúdo binário
    hist = client.get(f"/protocolos/{numero}/historico", headers=auth).json()
    assert any(len(item["anexos"]) == 2 for item in hist)

    # Download autenticado retorna bytes exatos + headers seguros
    dl_pdf = client.get(
        f"/protocolos/{numero}/anexos/{anexos[0]['id']}?download=true",
        headers=auth,
    )
    assert dl_pdf.status_code == 200
    assert dl_pdf.content == pdf_bytes
    assert dl_pdf.headers["content-type"] == "application/pdf"
    assert dl_pdf.headers["x-content-type-options"] == "nosniff"
    assert "attachment" in dl_pdf.headers["content-disposition"]

    dl_png = client.get(
        f"/protocolos/{numero}/anexos/{anexos[1]['id']}",
        headers=auth,
    )
    assert dl_png.status_code == 200
    assert dl_png.content == png_bytes

    # Isolamento: usuário de outro setor não consegue baixar o anexo
    client.post(
        "/usuarios",
        headers=auth,
        json={
            "nome": "Operador Obras",
            "email": "op-obras-anexo@example.com",
            "senha": "senha-segura-123",
            "papel": "operator",
            "departamento_chave": "obras",
        },
    )
    tok = client.post(
        "/auth/login",
        json={"email": "op-obras-anexo@example.com", "password": "senha-segura-123"},
    ).json()["access_token"]
    assert client.get(
        f"/protocolos/{numero}/anexos/{anexos[0]['id']}",
        headers={"Authorization": f"Bearer {tok}"},
    ).status_code == 404

    # Segurança: rejeita SVG e arquivo com magic bytes falsificados
    assert client.post(
        f"/protocolos/{numero}/comentarios",
        headers=auth,
        json={
            "comentario": "Tentativa SVG",
            "anexos": [{
                "nome_arquivo": "xss.svg",
                "content_type": "image/svg+xml",
                "conteudo_base64": base64.b64encode(b"<svg></svg>").decode(),
            }],
        },
    ).status_code == 400

    assert client.post(
        f"/protocolos/{numero}/comentarios",
        headers=auth,
        json={
            "comentario": "PDF falso",
            "anexos": [{
                "nome_arquivo": "falso.pdf",
                "content_type": "application/pdf",
                "conteudo_base64": base64.b64encode(b"<html>not a pdf</html>").decode(),
            }],
        },
    ).status_code == 400
