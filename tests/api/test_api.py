import datetime as dt

import pytest
from starlette.websockets import WebSocketDisconnect


def novo(client, auth, nome="Ana", depto="rh", desc="Teste"):
    origem = "suporte" if depto == "rh" else "rh"
    return client.post("/protocolos", headers=auth, json={
        "departamento_origem_chave": origem,
        "departamento_chave": depto,
        "descricao": nome if desc == "Teste" else desc,
    })


def criar_usuario_teste(client, auth, email, departamento):
    response = client.post(
        "/usuarios",
        headers=auth,
        json={
            "nome": email.split("@")[0],
            "email": email,
            "senha": "senha-segura-123",
            "papel": "atendente",
            "departamento_chave": departamento,
        },
    )
    assert response.status_code == 201, response.text
    user = response.json()
    login = client.post(
        "/auth/login",
        json={"email": email, "password": "senha-segura-123"},
    )
    assert login.status_code == 200, login.text
    return user["id"], {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_login_e_rotas_protegidas(client, auth):
    assert client.get("/protocolos").status_code == 401
    assert client.get("/protocolos", headers={"Authorization": "Bearer lixo"}).status_code == 401
    assert client.post("/auth/login", json={"email": "admin@lucia.com", "password": "errada"}).status_code == 401
    assert client.get("/auth/me", headers=auth).json()["papel"] == "master"


def test_login_normaliza_email(client):
    response = client.post(
        "/auth/login",
        json={"email": "  ADMIN@LUCIA.COM  ", "password": "senha-de-teste-1"},
    )

    assert response.status_code == 200
    assert response.json()["user"]["email"] == "admin@lucia.com"


def test_login_limita_tentativas_por_ip_e_email(client):
    payload = {"email": "nao-existe@example.com", "password": "senha-incorreta"}
    falhas = [client.post("/auth/login", json=payload) for _ in range(5)]
    bloqueado = client.post("/auth/login", json=payload)

    assert all(response.status_code == 401 for response in falhas)
    assert bloqueado.status_code == 429
    assert int(bloqueado.headers["Retry-After"]) > 0


def test_falha_de_login_registra_ip_observado(client, caplog):
    response = client.post(
        "/auth/login",
        json={"email": "log-ip-test@example.com", "password": "incorreta"},
    )

    assert response.status_code == 401
    assert "ip=testclient" in caplog.text


def test_login_rejeita_email_invalido(client):
    response = client.post(
        "/auth/login",
        json={"email": "nao-e-email", "password": "senha"},
    )

    assert response.status_code == 422


def test_departamentos_seed(client, auth):
    r = client.get("/departamentos", headers=auth)
    assert r.status_code == 200 and len(r.json()) == 9


def test_sla_por_departamento_e_permissao_de_configuracao(client, auth):
    atualizado = client.patch(
        "/departamentos/rh",
        headers=auth,
        json={"sla_horas": 24},
    )
    assert atualizado.status_code == 200
    assert atualizado.json()["sla_horas"] == 24

    protocolo = novo(client, auth).json()
    assert protocolo["sla_horas"] == 24
    assert protocolo["sla_due_at"]

    usuario = client.post(
        "/usuarios",
        headers=auth,
        json={
            "nome": "Atendente",
            "email": "sla-atendente@example.com",
            "senha": "senha-segura-123",
            "papel": "atendente",
            "departamento_chave": "rh",
        },
    )
    assert usuario.status_code == 201
    token = client.post(
        "/auth/login",
        json={"email": "sla-atendente@example.com", "password": "senha-segura-123"},
    ).json()["access_token"]
    atendente_headers = {"Authorization": f"******"}
    atendente_headers = {"Authorization": "Bearer " + token}
    assert client.patch(
        "/departamentos/rh",
        headers=atendente_headers,
        json={"sla_horas": 48},
    ).status_code == 403
    assert client.patch(
        "/departamentos/rh",
        headers=auth,
        json={"sla_horas": None},
    ).json()["sla_horas"] is None


def test_criar_protocolo_e_data_com_fuso(client, auth):
    r = novo(client, auth)
    assert r.status_code == 201
    p = r.json()
    assert p["numero"].endswith(f"-{p['id']:04d}")
    assert p["criado_em"].endswith("+00:00")  # navegador converte para horário local
    assert p["departamento_origem_chave"] == "suporte"
    assert p["departamento_chave"] == "rh"
    assert p["criado_por_nome"] == "Administrador"
    assert "nome_solicitante" not in p and "contato" not in p
    assert novo(client, auth, depto="inexistente").status_code == 400
    assert client.post("/protocolos", headers=auth, json={
        "departamento_origem_chave": "rh",
        "departamento_chave": "rh",
        "descricao": "Mesmo setor",
    }).status_code == 400


def test_cancelamento_mantem_protocolo_e_numero_unico(client, auth):
    a, b, c = (novo(client, auth, nome=f"N{i}").json() for i in range(3))
    cancelado = client.patch(
        f"/protocolos/{b['numero']}",
        headers=auth,
        json={"status": "Cancelado"},
    )
    assert cancelado.status_code == 200
    assert cancelado.json()["status"] == "Cancelado"
    assert client.get(f"/protocolos/{b['numero']}", headers=auth).status_code == 200
    assert client.delete(f"/protocolos/{b['numero']}", headers=auth).status_code == 405
    d = novo(client, auth, nome="depois").json()
    nums = {a["numero"], b["numero"], c["numero"], d["numero"]}
    assert len(nums) == 4


def test_listagem_filtros_paginacao(client, auth):
    for i in range(5):
        novo(client, auth, nome=f"Zeca{i}", depto="ti")
    r = client.get("/protocolos", headers=auth, params={"q": "zeca", "limit": 2})
    assert len(r.json()) == 2
    assert int(r.headers["X-Total-Count"]) == 5
    r2 = client.get("/protocolos", headers=auth, params={"q": "zeca", "limit": 2, "offset": 4})
    assert len(r2.json()) == 1
    assert all(p["departamento_chave"] == "ti" for p in client.get("/protocolos?departamento=ti", headers=auth).json())
    assert client.get("/protocolos?limit=9999", headers=auth).status_code == 422


def test_patch_status(client, auth):
    p = novo(client, auth).json()
    r = client.patch(f"/protocolos/{p['numero']}", headers=auth, json={"status": "Resolvido"})
    assert r.status_code == 200 and r.json()["status"] == "Resolvido"
    assert r.json()["resolvido_em"]
    historico = client.get(f"/protocolos/{p['numero']}/historico", headers=auth)
    assert historico.status_code == 200
    assert [item["event"] for item in historico.json()] == ["status_changed", "created"]
    assert historico.json()[0]["details"] == {"de": "Aberto", "para": "Resolvido"}
    assert client.patch(f"/protocolos/{p['numero']}", headers=auth, json={"status": "Qualquer"}).status_code == 422
    assert client.patch("/protocolos/nao-existe", headers=auth, json={"status": "Aberto"}).status_code == 404


@pytest.mark.parametrize(
    ("status_final", "status_invalido", "campo_data"),
    [
        ("Resolvido", "Aberto", "resolvido_em"),
        ("Cancelado", "Em andamento", "cancelado_em"),
    ],
)
def test_status_final_nao_pode_ser_reaberto(
    client,
    auth,
    status_final,
    status_invalido,
    campo_data,
):
    from sqlalchemy import select

    from app.db import database
    from app.db.models import Protocol

    p = novo(client, auth).json()
    finalizado = client.patch(
        f"/protocolos/{p['numero']}",
        headers=auth,
        json={"status": status_final},
    )
    assert finalizado.status_code == 200

    with database.SessionLocal() as db:
        protocolo_finalizado = db.scalar(
            select(Protocol).where(Protocol.numero == p["numero"])
        )
        assert protocolo_finalizado is not None
        data_finalizacao = getattr(protocolo_finalizado, campo_data)
        assert data_finalizacao is not None

    transicao_invalida = client.patch(
        f"/protocolos/{p['numero']}",
        headers=auth,
        json={"status": status_invalido},
    )
    assert transicao_invalida.status_code == 409

    with database.SessionLocal() as db:
        protocolo_atual = db.scalar(
            select(Protocol).where(Protocol.numero == p["numero"])
        )
        assert protocolo_atual is not None
        assert protocolo_atual.status == status_final
        assert getattr(protocolo_atual, campo_data) == data_finalizacao
    historico = client.get(
        f"/protocolos/{p['numero']}/historico",
        headers=auth,
    ).json()
    assert [item["event"] for item in historico].count("status_changed") == 1


def test_fila_encaminha_automaticamente_para_o_segundo_setor(client, auth):
    _, rh = criar_usuario_teste(
        client,
        auth,
        "fila-rh@example.com",
        "rh",
    )
    _, financeiro = criar_usuario_teste(
        client,
        auth,
        "fila-financeiro@example.com",
        "financeiro",
    )
    protocolo = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": "suporte",
            "departamento_chave": "rh",
            "departamento_proximo_chave": "financeiro",
            "descricao": "Solicitação que passa por dois setores",
        },
    )
    assert protocolo.status_code == 201, protocolo.text
    numero = protocolo.json()["numero"]
    assert protocolo.json()["departamento_proximo_chave"] == "financeiro"
    assert client.get(f"/protocolos/{numero}", headers=rh).status_code == 200
    assert client.get(f"/protocolos/{numero}", headers=financeiro).status_code == 200

    etapa_rh = client.patch(
        f"/protocolos/{numero}",
        headers=rh,
        json={"status": "Resolvido"},
    )
    assert etapa_rh.status_code == 200, etapa_rh.text
    assert etapa_rh.json()["status"] == "Aberto"
    assert etapa_rh.json()["departamento_chave"] == "financeiro"
    assert etapa_rh.json()["departamento_anterior_chave"] == "rh"
    assert etapa_rh.json()["departamento_proximo_chave"] is None
    assert etapa_rh.json()["resolvido_em"] is None
    assert client.patch(
        f"/protocolos/{numero}",
        headers=rh,
        json={"status": "Em andamento"},
    ).status_code == 403

    etapa_financeiro = client.patch(
        f"/protocolos/{numero}",
        headers=financeiro,
        json={"status": "Resolvido"},
    )
    assert etapa_financeiro.status_code == 200
    assert etapa_financeiro.json()["status"] == "Resolvido"
    assert etapa_financeiro.json()["resolvido_em"] is not None
    historico = client.get(
        f"/protocolos/{numero}/historico",
        headers=auth,
    ).json()
    encaminhamento = next(
        item for item in historico if item["event"] == "department_handoff"
    )
    assert encaminhamento["details"]["de"] == "rh"
    assert encaminhamento["details"]["para"] == "financeiro"


def test_fila_rejeita_setores_repetidos(client, auth):
    response = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": "suporte",
            "departamento_chave": "rh",
            "departamento_proximo_chave": "suporte",
            "descricao": "Origem repetida como próximo setor",
        },
    )
    assert response.status_code == 400


def test_mencoes_sao_individuais_persistentes_e_limitadas_aos_setores(client, auth):
    mention_id, financeiro = criar_usuario_teste(
        client,
        auth,
        "mencao-financeiro@example.com",
        "financeiro",
    )
    fora_do_fluxo_id, fora_do_fluxo = criar_usuario_teste(
        client,
        auth,
        "mencao-dev@example.com",
        "dev",
    )
    protocolo = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": "suporte",
            "departamento_chave": "rh",
            "departamento_proximo_chave": "financeiro",
            "descricao": "Solicitação para testar menções",
        },
    ).json()
    numero = protocolo["numero"]
    mencionaveis = client.get(
        f"/protocolos/{numero}/mencionaveis",
        headers=auth,
    )
    assert mencionaveis.status_code == 200
    assert mention_id in {user["id"] for user in mencionaveis.json()}
    assert fora_do_fluxo_id not in {user["id"] for user in mencionaveis.json()}

    comentario = client.post(
        f"/protocolos/{numero}/comentarios",
        headers=auth,
        json={
            "comentario": "@mencao-financeiro confira o cálculo.",
            "mencoes_user_ids": [mention_id],
        },
    )
    assert comentario.status_code == 201, comentario.text
    mencoes = client.get("/notificacoes/mencoes", headers=financeiro).json()
    assert mencoes["unread_count"] == 1
    assert mencoes["items"][0]["protocolo_numero"] == numero
    assert mencoes["items"][0]["comentario"] == "@mencao-financeiro confira o cálculo."

    sem_mencao = client.get("/notificacoes/mencoes", headers=fora_do_fluxo).json()
    assert sem_mencao["items"] == []
    assert sem_mencao["unread_count"] == 0
    assert client.patch(
        f"/notificacoes/mencoes/{mencoes['items'][0]['id']}/lida",
        headers=fora_do_fluxo,
    ).status_code == 404
    assert client.post(
        f"/protocolos/{numero}/comentarios",
        headers=auth,
        json={
            "comentario": "@mencao-dev esta pessoa não participa do protocolo.",
            "mencoes_user_ids": [fora_do_fluxo_id],
        },
    ).status_code == 400

    notification_id = mencoes["items"][0]["id"]
    assert client.patch(
        f"/notificacoes/mencoes/{notification_id}/lida",
        headers=financeiro,
    ).status_code == 200
    assert client.get("/notificacoes/mencoes", headers=financeiro).json()[
        "unread_count"
    ] == 0


def test_dashboard_resumo(client, auth):
    r = client.get("/dashboard/resumo", headers=auth)
    assert r.status_code == 200
    d = r.json()
    assert d["total"] == sum(d["por_status"].values()) > 0
    assert len(d["ultimos_7_dias"]) == 7
    assert sum(x["total"] for x in d["ultimos_7_dias"]) == d["total"]  # tudo foi criado hoje
    assert len(d["recentes"]) == 5
    assert d["atrasados"] >= 0
    assert isinstance(d["atrasados_por_departamento"], dict)


def test_dashboard_mede_atrasos_e_tempo_medio_de_resolucao(client, auth):
    from sqlalchemy import select

    from app.db import database
    from app.db.models import Protocol

    with database.SessionLocal() as db:
        anteriores = list(db.scalars(
            select(Protocol).where(
                Protocol.status == "Resolvido",
                Protocol.resolvido_em.is_not(None),
            )
        ))
    soma_anterior = sum(
        (item.resolvido_em - item.criado_em).total_seconds() / 3600
        for item in anteriores
    )
    assert client.patch(
        "/departamentos/dev",
        headers=auth,
        json={"sla_horas": 2},
    ).status_code == 200
    atrasado = novo(client, auth, nome="Atrasado SLA", depto="dev").json()
    resolvido = novo(client, auth, nome="Resolvido SLA", depto="dev").json()
    resposta_resolvido = client.patch(
        f"/protocolos/{resolvido['numero']}",
        headers=auth,
        json={"status": "Resolvido"},
    )
    assert resposta_resolvido.status_code == 200

    agora = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    resolvido_em = dt.datetime.fromisoformat(
        resposta_resolvido.json()["resolvido_em"]
    ).astimezone(dt.timezone.utc).replace(tzinfo=None)
    with database.SessionLocal.begin() as db:
        atrasado_obj = db.get(Protocol, atrasado["id"])
        atrasado_obj.criado_em = agora - dt.timedelta(hours=4)
        atrasado_obj.sla_due_at = agora - dt.timedelta(hours=2)
        resolvido_obj = db.get(Protocol, resolvido["id"])
        resolvido_obj.criado_em = resolvido_em - dt.timedelta(hours=5)

    resumo = client.get("/dashboard/resumo", headers=auth).json()
    assert resumo["atrasados_por_departamento"]["dev"] == 1
    esperado = (soma_anterior + 5) / (len(anteriores) + 1)
    assert abs(resumo["tempo_medio_resolucao_horas"] - esperado) < 0.01
    assert 4.9 <= resumo["tempo_medio_por_departamento_horas"]["dev"] <= 5.1
    assert client.patch(
        "/departamentos/dev",
        headers=auth,
        json={"sla_horas": None},
    ).status_code == 200


def test_usuarios_so_admin_e_trocar_senha(client, auth):
    r = client.post("/usuarios", headers=auth, json={"nome": "Ate", "email": "ate@x.com", "senha": "12345678", "papel": "atendente"})
    assert r.status_code == 201
    tok = client.post("/auth/login", json={"email": "ate@x.com", "password": "12345678"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert client.get("/usuarios", headers=h).status_code == 403
    assert client.post("/auth/trocar-senha", headers=h, json={"senha_atual": "errada", "senha_nova": "novasenha1"}).status_code == 400
    assert client.post("/auth/trocar-senha", headers=h, json={"senha_atual": "12345678", "senha_nova": "novasenha1"}).status_code == 200
    assert client.get("/auth/me", headers=h).status_code == 401
    assert client.post("/auth/login", json={"email": "ate@x.com", "password": "novasenha1"}).status_code == 200


def test_admin_edita_desativa_e_redefine_senha_de_usuarios(client, auth):
    created = client.post(
        "/usuarios",
        headers=auth,
        json={
            "nome": "Conta de teste",
            "email": "conta-ciclo@example.com",
            "senha": "senha-inicial-123",
            "papel": "atendente",
            "departamento_chave": "rh",
        },
    )
    assert created.status_code == 201
    user_id = created.json()["id"]
    old_token = client.post(
        "/auth/login",
        json={"email": "conta-ciclo@example.com", "password": "senha-inicial-123"},
    ).json()["access_token"]
    user_headers = {"Authorization": f"Bearer {old_token}"}

    updated = client.patch(
        f"/usuarios/{user_id}",
        headers=auth,
        json={
            "nome": "Conta atualizada",
            "email": "CONTA-ATUALIZADA@example.com",
            "departamento_chave": "ti",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["nome"] == "Conta atualizada"
    assert updated.json()["email"] == "conta-atualizada@example.com"
    assert updated.json()["departamento_chave"] == "ti"
    assert client.get("/auth/me", headers=user_headers).status_code == 401
    before_reset = client.post(
        "/auth/login",
        json={"email": "conta-atualizada@example.com", "password": "senha-inicial-123"},
    ).json()["access_token"]

    reset = client.post(
        f"/usuarios/{user_id}/reset-senha",
        headers=auth,
        json={"senha_nova": "senha-administrativa-123"},
    )
    assert reset.status_code == 200
    assert client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {before_reset}"},
    ).status_code == 401
    assert client.post(
        "/auth/login",
        json={"email": "conta-atualizada@example.com", "password": "senha-inicial-123"},
    ).status_code == 401
    login = client.post(
        "/auth/login",
        json={"email": "conta-atualizada@example.com", "password": "senha-administrativa-123"},
    )
    assert login.status_code == 200
    new_token = login.json()["access_token"]

    disabled = client.patch(
        f"/usuarios/{user_id}",
        headers=auth,
        json={"ativo": False},
    )
    assert disabled.status_code == 200 and disabled.json()["ativo"] is False
    assert client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {new_token}"},
    ).status_code == 401
    assert client.post(
        "/auth/login",
        json={"email": "conta-atualizada@example.com", "password": "senha-administrativa-123"},
    ).status_code == 401

    reactivated = client.patch(
        f"/usuarios/{user_id}",
        headers=auth,
        json={"ativo": True},
    )
    assert reactivated.status_code == 200 and reactivated.json()["ativo"] is True
    assert client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {new_token}"},
    ).status_code == 401
    assert client.post(
        "/auth/login",
        json={"email": "conta-atualizada@example.com", "password": "senha-administrativa-123"},
    ).status_code == 200
    assert any(
        account["id"] == user_id and account["ativo"] is True
        for account in client.get("/usuarios", headers=auth).json()
    )
    admin_id = client.get("/auth/me", headers=auth).json()["id"]
    assert client.patch(
        f"/usuarios/{admin_id}",
        headers=auth,
        json={"ativo": False},
    ).status_code == 409
    assert client.get("/atendentes", headers=auth).status_code == 404


def test_websocket_exige_ticket_de_uso_unico_e_recebe_broadcast(client, auth):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws?ticket=invalido"):
            pass
    ticket_response = client.post("/auth/ws-ticket", headers=auth, json={})
    assert ticket_response.status_code == 200
    ticket = ticket_response.json()["ticket"]
    assert ticket_response.json()["expires_in"] == 60
    with client.websocket_connect(f"/ws?ticket={ticket}") as ws:
        p = novo(client, auth, nome="Realtime").json()
        msg = ws.receive_json()
        assert msg["tipo"] == "novo_protocolo" and msg["protocolo"] == p["numero"]
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws?ticket={ticket}"):
            pass


def test_websocket_envia_alerta_personalizado_de_mencao(client, auth):
    mention_id, user_headers = criar_usuario_teste(
        client,
        auth,
        "websocket-mencao@example.com",
        "rh",
    )
    protocolo = novo(client, auth, nome="Menção em tempo real").json()
    ticket = client.post(
        "/auth/ws-ticket",
        headers=user_headers,
        json={},
    ).json()["ticket"]

    with client.websocket_connect(f"/ws?ticket={ticket}") as websocket:
        comentario = client.post(
            f"/protocolos/{protocolo['numero']}/comentarios",
            headers=auth,
            json={
                "comentario": "@websocket-mencao veja a atualização.",
                "mencoes_user_ids": [mention_id],
            },
        )
        assert comentario.status_code == 201
        evento = websocket.receive_json()

    assert evento["tipo"] == "nova_mencao"
    assert "mencionou você" in evento["mensagem"]
    assert "mencionados_user_ids" not in evento


def test_websocket_descreve_a_atualizacao_do_protocolo(client, auth):
    _, rh = criar_usuario_teste(
        client,
        auth,
        "websocket-status@example.com",
        "rh",
    )
    protocolo = novo(client, auth, nome="Alerta de status").json()
    ticket = client.post("/auth/ws-ticket", headers=rh, json={}).json()["ticket"]

    with client.websocket_connect(f"/ws?ticket={ticket}") as websocket:
        atualizado = client.patch(
            f"/protocolos/{protocolo['numero']}",
            headers=rh,
            json={"status": "Em andamento"},
        )
        assert atualizado.status_code == 200
        evento = websocket.receive_json()

    assert evento["tipo"] == "protocolo_atualizado"
    assert evento["protocolo"] == protocolo["numero"]
    assert "status Aberto → Em andamento" in evento["mensagem"]


def test_reset_admin_fecha_websocket_do_usuario(client, auth):
    created = client.post(
        "/usuarios",
        headers=auth,
        json={
            "nome": "Conta websocket",
            "email": "ws-reset@example.com",
            "senha": "senha-inicial-123",
            "papel": "atendente",
            "departamento_chave": "rh",
        },
    )
    assert created.status_code == 201
    login = client.post(
        "/auth/login",
        json={"email": "ws-reset@example.com", "password": "senha-inicial-123"},
    ).json()
    user_headers = {"Authorization": f"Bearer {login['access_token']}"}
    ticket = client.post("/auth/ws-ticket", headers=user_headers, json={}).json()["ticket"]

    with client.websocket_connect(f"/ws?ticket={ticket}") as websocket:
        reset = client.post(
            f"/usuarios/{created.json()['id']}/reset-senha",
            headers=auth,
            json={"senha_nova": "senha-redefinida-123"},
        )
        assert reset.status_code == 200
        with pytest.raises(WebSocketDisconnect) as disconnect:
            websocket.receive_text()
        assert disconnect.value.code == 4401


def test_postgresql_database_url_is_supported():
    from app.core.config import Settings

    settings = Settings(
        _env_file=None,
        DATABASE_URL="postgresql+psycopg://u:p@localhost/db",
        SECRET_KEY="test-secret",
    )
    assert settings.DATABASE_URL.startswith("postgresql+psycopg://")
