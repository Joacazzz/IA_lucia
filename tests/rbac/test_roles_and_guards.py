from sqlalchemy import select

from app.core.rbac import ROLE_DEFAULTS
from app.db import database
from app.db.models import User
from app.services.memory import MemoryService


def _criar_e_logar(client, headers, email, *, papel, setor=None):
    resp = client.post(
        "/usuarios",
        headers=headers,
        json={
            "nome": email.split("@")[0],
            "email": email,
            "senha": "senha-segura-123",
            "papel": papel,
            "departamento_chave": setor,
        },
    )
    assert resp.status_code == 201, resp.text
    user = resp.json()
    tok = client.post(
        "/auth/login",
        json={"email": email, "password": "senha-segura-123"},
    ).json()["access_token"]
    return user, {"Authorization": f"Bearer {tok}"}


def test_matriz_canonica_de_roles_e_permissoes():
    expected = {
        "user": {"protocol:own", "memory:individual"},
        "operator": {"protocol:own", "protocol:queue", "protocol:approve", "memory:individual"},
        "admin": {
            "protocol:own",
            "protocol:queue",
            "protocol:approve",
            "memory:individual",
            "memory:global_manage",
            "metrics:read",
            "users:manage_ops",
        },
        "master": {
            "protocol:own",
            "protocol:queue",
            "protocol:approve",
            "memory:individual",
            "memory:global_manage",
            "memory:audit",
            "metrics:read",
            "users:manage_ops",
            "users:manage_all",
            "system:config",
        },
    }
    all_canonical = expected["master"]
    for role_key, allowed in expected.items():
        perms = set(ROLE_DEFAULTS[role_key]["permissoes"])
        assert allowed <= perms
        forbidden = all_canonical - allowed
        assert not (forbidden & perms), f"Role {role_key} não deveria ter {forbidden & perms}"


def test_trava_1_protecao_do_ultimo_master(client, auth):
    me = client.get("/auth/me", headers=auth).json()
    assert me["papel"] == "master"
    master_id = me["id"]

    # Com apenas 1 MASTER ativo: não pode rebaixar, desativar nem excluir -> 409 Conflict
    demote = client.patch(f"/usuarios/{master_id}", headers=auth, json={"papel": "admin"})
    assert demote.status_code == 409
    assert demote.json()["detail"] == "Não é possível remover ou rebaixar o último MASTER ativo"

    disable = client.patch(f"/usuarios/{master_id}", headers=auth, json={"ativo": False})
    assert disable.status_code == 409
    assert disable.json()["detail"] == "Não é possível remover ou rebaixar o último MASTER ativo"

    delete = client.delete(f"/usuarios/{master_id}", headers=auth)
    assert delete.status_code == 409
    assert delete.json()["detail"] == "Não é possível remover ou rebaixar o último MASTER ativo"

    # Cria um segundo MASTER -> agora é permitido rebaixar/desativar/excluir o segundo
    second_master, _ = _criar_e_logar(client, auth, "master-2@example.com", papel="master")
    assert client.patch(
        f"/usuarios/{second_master['id']}",
        headers=auth,
        json={"papel": "admin"},
    ).status_code == 200

    # Voltando a ter só 1 MASTER ativo -> a trava volta a bloquear
    assert client.patch(
        f"/usuarios/{master_id}",
        headers=auth,
        json={"papel": "admin"},
    ).status_code == 409

    # Testa exclusão permitida quando há 2 masters ativos
    third_master, _ = _criar_e_logar(client, auth, "master-3@example.com", papel="master")
    assert client.delete(f"/usuarios/{third_master['id']}", headers=auth).status_code == 200


def test_trava_2_teto_de_promocao_do_admin(client, auth):
    master_id = client.get("/auth/me", headers=auth).json()["id"]
    admin_1, admin_1_headers = _criar_e_logar(
        client, auth, "admin-teto-1@example.com", papel="admin", setor="ti"
    )
    admin_2, _ = _criar_e_logar(
        client, auth, "admin-teto-2@example.com", papel="admin", setor="rh"
    )

    # ADMIN PODE criar e editar USER e OPERATOR
    user_acc, _ = _criar_e_logar(
        client, admin_1_headers, "user-por-admin@example.com", papel="user"
    )
    op_acc, _ = _criar_e_logar(
        client, admin_1_headers, "op-por-admin@example.com", papel="operator", setor="rh"
    )
    assert client.patch(
        f"/usuarios/{user_acc['id']}",
        headers=admin_1_headers,
        json={"papel": "operator", "departamento_chave": "rh"},
    ).status_code == 200

    # ADMIN NÃO pode criar ADMIN ou MASTER -> 403
    for role_proibida in ("admin", "master"):
        resp = client.post(
            "/usuarios",
            headers=admin_1_headers,
            json={
                "nome": f"Tentativa {role_proibida}",
                "email": f"tentativa-{role_proibida}@example.com",
                "senha": "senha-segura-123",
                "papel": role_proibida,
            },
        )
        assert resp.status_code == 403, resp.text

    # ADMIN NÃO pode promover ninguém para ADMIN ou MASTER -> 403
    for role_proibida in ("admin", "master"):
        assert client.patch(
            f"/usuarios/{op_acc['id']}",
            headers=admin_1_headers,
            json={"papel": role_proibida},
        ).status_code == 403

    # ADMIN NÃO pode tocar (editar, desativar, resetar senha ou excluir) em ADMIN ou MASTER -> 403
    for protected_id in (admin_1["id"], admin_2["id"], master_id):
        assert client.patch(
            f"/usuarios/{protected_id}",
            headers=admin_1_headers,
            json={"nome": "Alteração indevida"},
        ).status_code == 403
        assert client.post(
            f"/usuarios/{protected_id}/reset-senha",
            headers=admin_1_headers,
            json={"senha_nova": "nova-senha-123"},
        ).status_code == 403
        assert client.delete(
            f"/usuarios/{protected_id}",
            headers=admin_1_headers,
        ).status_code == 403


def test_trava_3_filtro_row_level_user_vs_operator_admin_master(client, auth):
    user_a, user_a_headers = _criar_e_logar(
        client, auth, "user-row-a@example.com", papel="user", setor="rh"
    )
    _, user_b_headers = _criar_e_logar(
        client, auth, "user-row-b@example.com", papel="user", setor="rh"
    )
    _, op_rh_headers = _criar_e_logar(
        client, auth, "operator-row-rh@example.com", papel="operator", setor="rh"
    )
    _, admin_headers = _criar_e_logar(
        client, auth, "admin-row@example.com", papel="admin", setor="ti"
    )

    # USER A e USER B abrem protocolos próprios para o RH
    proto_a = client.post(
        "/protocolos",
        headers=user_a_headers,
        json={"departamento_chave": "rh", "descricao": "Solicitação privada do User A"},
    )
    assert proto_a.status_code == 201, proto_a.text
    num_a = proto_a.json()["numero"]

    proto_b = client.post(
        "/protocolos",
        headers=user_b_headers,
        json={"departamento_chave": "rh", "descricao": "Solicitação privada do User B"},
    )
    assert proto_b.status_code == 201, proto_b.text
    num_b = proto_b.json()["numero"]

    # USER A vê APENAS seus próprios protocolos (mesmo pertencendo ao setor RH!)
    lista_a = {item["numero"] for item in client.get("/protocolos?limit=200", headers=user_a_headers).json()}
    assert lista_a == {num_a}
    assert client.get(f"/protocolos/{num_b}", headers=user_a_headers).status_code == 404

    # USER não pode transicionar fila nem acessar dashboard
    assert client.post(
        f"/protocolos/{num_a}/transicoes",
        headers=user_a_headers,
        json={"para_estado": "EM_EXECUCAO"},
    ).status_code == 403
    assert client.get("/dashboard/resumo", headers=user_a_headers).status_code == 403

    # OPERATOR acessa a fila operacional do setor RH (vê tanto A quanto B) e pode transicionar
    lista_op = {item["numero"] for item in client.get("/protocolos?limit=200", headers=op_rh_headers).json()}
    assert {num_a, num_b} <= lista_op
    assert client.post(
        f"/protocolos/{num_a}/transicoes",
        headers=op_rh_headers,
        json={"para_estado": "EM_EXECUCAO"},
    ).status_code == 200
    # OPERATOR não tem metrics:read
    assert client.get("/dashboard/resumo", headers=op_rh_headers).status_code == 403

    # ADMIN tem metrics:read, mas NÃO tem system:config
    assert client.get("/dashboard/resumo", headers=admin_headers).status_code == 200
    assert client.get("/admin/system/config", headers=admin_headers).status_code == 403
    # MASTER tem system:config
    assert client.get("/admin/system/config", headers=auth).status_code == 200


def test_trava_4_injecao_silenciosa_de_memoria_e_auditoria_exclusiva_master(client, auth):
    user_acc, user_headers = _criar_e_logar(
        client, auth, "user-mem-silent@example.com", papel="user"
    )
    _, op_headers = _criar_e_logar(
        client, auth, "op-mem-silent@example.com", papel="operator", setor="rh"
    )
    _, admin_headers = _criar_e_logar(
        client, auth, "admin-mem-silent@example.com", papel="admin", setor="ti"
    )

    # USER e OPERATOR não podem criar memória global
    for h in (user_headers, op_headers):
        assert client.post(
            "/memoria/longo-prazo",
            headers=h,
            json={
                "scope_type": "global",
                "categoria": "fato",
                "titulo": "Regra indevida",
                "conteudo": "Tentativa sem permissão.",
            },
        ).status_code == 403

    # ADMIN cria 1 regra global aprovada e 1 rascunho pendente de aprovação
    global_ok = client.post(
        "/memoria/longo-prazo",
        headers=admin_headers,
        json={
            "scope_type": "global",
            "categoria": "decisao",
            "titulo": "Política global aprovada",
            "conteudo": "Sempre validar SLA antes de responder solicitações urgentes.",
            "aprovar": True,
        },
    )
    assert global_ok.status_code == 201, global_ok.text
    assert global_ok.json()["aprovada"] is True
    assert global_ok.json()["aprovada_por_role"] == "admin"

    global_draft = client.post(
        "/memoria/longo-prazo",
        headers=admin_headers,
        json={
            "scope_type": "global",
            "categoria": "fato",
            "titulo": "Rascunho global não aprovado",
            "conteudo": "Rascunho pendente que não deve ser injetado.",
            "aprovar": False,
        },
    )
    assert global_draft.status_code == 201
    assert global_draft.json()["aprovada"] is False

    # USER cria memória individual própria
    indiv = client.post(
        "/memoria/longo-prazo",
        headers=user_headers,
        json={
            "scope_type": "usuario",
            "categoria": "preferencia",
            "titulo": "Preferência individual do usuário",
            "conteudo": "Prefere respostas resumidas sobre SLA.",
        },
    )
    assert indiv.status_code == 201

    # Verificação na camada de serviço (MemoryService): carrega globais aprovadas + individuais
    with database.SessionLocal() as db:
        silent = MemoryService.load_silent_context(
            db,
            user_acc,
            query="SLA urgente",
        )
        global_ids = {m.id for m in silent["global_memories"]}
        indiv_ids = {m.id for m in silent["individual_memories"]}
        assert global_ok.json()["id"] in global_ids
        assert global_draft.json()["id"] not in global_ids
        assert indiv.json()["id"] in indiv_ids

    # Pipeline de chat HTTP e WebSocket NÃO expõe metadados de memória para USER, OPERATOR e ADMIN
    forbidden_keys = {
        "_memory_context",
        "injected_memories",
        "global_memories",
        "individual_memories",
        "memory_metadata",
        "embedding",
    }
    for headers in (user_headers, op_headers, admin_headers):
        chat_http = client.post(
            "/memoria/chat",
            headers=headers,
            json={"mensagem": "Como funciona o SLA urgente?"},
        )
        assert chat_http.status_code == 200, chat_http.text
        assert not (forbidden_keys & set(chat_http.json().keys()))

        ws_ticket = client.post("/auth/ws-ticket", headers=headers, json={}).json()["ticket"]
        with client.websocket_connect(f"/ws?ticket={ws_ticket}") as ws:
            ws.send_json({"tipo": "chat", "mensagem": "Resumo sobre SLA urgente"})
            ws_resp = ws.receive_json()
            assert ws_resp["tipo"] == "chat_resposta"
            assert not (forbidden_keys & set(ws_resp.keys()))

    # Auditoria GET /admin/memories/audit é EXCLUSIVA para MASTER
    assert client.get("/admin/memories/audit", headers=user_headers).status_code == 403
    assert client.get("/admin/memories/audit", headers=op_headers).status_code == 403
    assert client.get("/admin/memories/audit", headers=admin_headers).status_code == 403

    audit = client.get("/admin/memories/audit", headers=auth)
    assert audit.status_code == 200, audit.text
    audit_body = audit.json()
    assert audit_body["total_globais_aprovadas"] >= 1
    assert audit_body["total_globais_pendentes"] >= 1
    assert audit_body["total_individuais"] >= 1
    assert any(m["id"] == global_ok.json()["id"] for m in audit_body["memorias"])
    assert any(m["id"] == indiv.json()["id"] for m in audit_body["memorias"])


def test_somente_master_edita_dados_cadastrais_do_departamento(client, auth):
    _, admin_headers = _criar_e_logar(
        client, auth, "admin-depto-edit@example.com", papel="admin", setor="ti"
    )

    # ADMIN não pode editar ramal, email ou horário do departamento -> 403
    assert client.patch(
        "/departamentos/suporte",
        headers=admin_headers,
        json={"ramal": "9999", "horario": "Seg-Sex 09h-19h"},
    ).status_code == 403

    # ADMIN continua podendo configurar SLA
    assert client.patch(
        "/departamentos/suporte",
        headers=admin_headers,
        json={"sla_horas": 16},
    ).status_code == 200

    # MASTER pode editar ramal, email, horário e descrição
    updated = client.patch(
        "/departamentos/suporte",
        headers=auth,
        json={
            "ramal": "2040",
            "email": "SUPORTE.NOVO@EMPRESA.COM.BR",
            "horario": "Seg-Sex 07h30-19h00",
            "descricao": "Atendimento técnico atualizado.",
            "sla_horas": None,
        },
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["ramal"] == "2040"
    assert body["email"] == "suporte.novo@empresa.com.br"
    assert body["horario"] == "Seg-Sex 07h30-19h00"
    assert body["descricao"] == "Atendimento técnico atualizado."
    assert body["sla_horas"] is None

    # ADMIN não pode criar novo departamento -> 403
    assert client.post(
        "/departamentos",
        headers=admin_headers,
        json={"chave": "logistica-teste", "nome": "Logística"},
    ).status_code == 403

    # MASTER cria departamento dinamicamente sem hardcode, desativa e reativa
    novo_depto = client.post(
        "/departamentos",
        headers=auth,
        json={
            "chave": "logistica-teste",
            "nome": "Logística e Frota",
            "icone": "🚚",
            "ramal": "1099",
            "email": "logistica@empresa.com.br",
            "horario": "Seg-Sex 07h-17h",
            "sla_horas": 12,
        },
    )
    assert novo_depto.status_code == 201, novo_depto.text
    assert novo_depto.json()["nome"] == "Logística e Frota"

    # MASTER desativa (some da listagem padrão, aparece em incluir_inativos=true)
    assert client.patch(
        "/departamentos/logistica-teste",
        headers=auth,
        json={"ativo": False},
    ).status_code == 200
    ativos = {d["chave"] for d in client.get("/departamentos", headers=auth).json()}
    todos = {d["chave"] for d in client.get("/departamentos?incluir_inativos=true", headers=auth).json()}
    assert "logistica-teste" not in ativos
    assert "logistica-teste" in todos

    # MASTER pode renomear e reativar (deixamos inativo no fim para não alterar contagem do seed)
    assert client.patch(
        "/departamentos/logistica-teste",
        headers=auth,
        json={"nome": "Logística Integrada", "ativo": True},
    ).json()["nome"] == "Logística Integrada"
    assert client.patch(
        "/departamentos/logistica-teste",
        headers=auth,
        json={"ativo": False},
    ).status_code == 200
