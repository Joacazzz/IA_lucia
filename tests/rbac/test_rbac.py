import pytest
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect


def criar_usuario(client, auth, email, papel="admin", setor=None):
    response = client.post(
        "/usuarios",
        headers=auth,
        json={
            "nome": email.split("@")[0],
            "email": email,
            "senha": "senha-segura-123",
            "papel": papel,
            "departamento_chave": setor,
        },
    )
    assert response.status_code == 201, response.text
    login = client.post(
        "/auth/login",
        json={"email": email, "password": "senha-segura-123"},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def criar_role(client, headers, chave, permissoes):
    return client.post(
        "/roles",
        headers=headers,
        json={
            "chave": chave,
            "nome": chave.replace("-", " ").title(),
            "descricao": "Role de teste",
            "permissoes": permissoes,
        },
    )


def test_somente_usuarios_de_ti_e_dev_criam_roles(client, auth):
    permissoes = ["protocolos.read"]
    assert criar_role(client, auth, "admin-sem-setor", permissoes).status_code == 403

    usuario_rh = criar_usuario(client, auth, "admin-rh@example.com", setor="rh")
    assert criar_role(client, usuario_rh, "admin-do-rh", permissoes).status_code == 403

    usuario_ti = criar_usuario(client, auth, "admin-ti@example.com", setor="ti")
    role_ti = criar_role(client, usuario_ti, "role-ti", permissoes)
    assert role_ti.status_code == 201, role_ti.text
    assert criar_role(client, usuario_ti, "role-ti", permissoes).status_code == 409

    usuario_dev = criar_usuario(client, auth, "admin-dev@example.com", setor="dev")
    role_dev = criar_role(client, usuario_dev, "role-dev", permissoes)
    assert role_dev.status_code == 201, role_dev.text


def test_roles_rejeitam_permissao_desconhecida_e_aplicam_permissoes(client, auth):
    usuario_ti = criar_usuario(client, auth, "admin-validacao@example.com", setor="ti")
    resposta_invalida = criar_role(client, usuario_ti, "role-invalida", ["usuarios.root"])
    assert resposta_invalida.status_code == 400

    role = criar_role(client, usuario_ti, "somente-leitura", ["protocolos.read"])
    assert role.status_code == 201, role.text

    leitor = criar_usuario(
        client,
        auth,
        "leitor@example.com",
        papel="somente-leitura",
        setor="suporte",
    )
    perfil = client.get("/auth/me", headers=leitor).json()
    assert perfil["papel_nome"] == "Somente Leitura"
    assert perfil["permissoes"] == ["protocolos.read"]
    assert client.get("/protocolos", headers=leitor).status_code == 200
    assert client.get("/dashboard/resumo", headers=leitor).status_code == 403
    assert client.post(
        "/protocolos",
        headers=leitor,
        json={
            "departamento_chave": "rh",
            "descricao": "Não pode criar",
        },
    ).status_code == 403


def test_websocket_exige_permissao_de_leitura_de_protocolos(client, auth):
    usuario_ti = criar_usuario(client, auth, "admin-ws@example.com", setor="ti")
    role = criar_role(client, usuario_ti, "sem-protocolos", ["dashboard.read"])
    assert role.status_code == 201, role.text

    usuario = criar_usuario(
        client,
        auth,
        "sem-protocolos@example.com",
        papel="sem-protocolos",
        setor="suporte",
    )
    ticket = client.post("/auth/ws-ticket", headers=usuario, json={})
    assert ticket.status_code == 403


def test_escopo_de_protocolos_e_dashboard_por_setor(client, auth):
    rh = criar_usuario(
        client,
        auth,
        "atendente-rh@example.com",
        papel="atendente",
        setor="rh",
    )
    protocolos_anteriores = client.get("/protocolos", headers=rh).json()
    numeros_anteriores = {item["numero"] for item in protocolos_anteriores}
    protocolo_rh = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": "juridico",
            "departamento_chave": "rh",
            "descricao": "RH",
        },
    ).json()
    protocolo_juridico = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": "rh",
            "departamento_chave": "juridico",
            "descricao": "Jurídico",
        },
    ).json()

    protocolos = client.get("/protocolos", headers=rh)
    assert protocolos.status_code == 200
    numeros_visiveis = {item["numero"] for item in protocolos.json()}
    assert numeros_visiveis == numeros_anteriores | {
        protocolo_rh["numero"],
        protocolo_juridico["numero"],
    }
    assert int(protocolos.headers["X-Total-Count"]) == len(numeros_visiveis)
    assert client.get(
        f"/protocolos/{protocolo_juridico['numero']}",
        headers=rh,
    ).status_code == 200
    filtrados_por_juridico = client.get(
        "/protocolos?departamento=juridico",
        headers=rh,
    ).json()
    assert protocolo_juridico["numero"] in {
        item["numero"] for item in filtrados_por_juridico
    }
    assert all(
        item["departamento_origem_chave"] == "juridico"
        or item["departamento_chave"] == "juridico"
        for item in filtrados_por_juridico
    )
    resumo = client.get("/dashboard/resumo", headers=rh).json()
    expected_by_destination = {}
    for item in protocolos.json():
        department = item["departamento_chave"]
        expected_by_destination[department] = expected_by_destination.get(department, 0) + 1
    assert resumo["por_departamento"] == expected_by_destination
    protocolos_anteriores_por_destino = sum(
        item["departamento_chave"] == "rh" for item in protocolos_anteriores
    )
    assert resumo["por_departamento"]["rh"] == protocolos_anteriores_por_destino + 1
    novo_protocolo = client.post(
        "/protocolos",
        headers=rh,
        json={
            "departamento_chave": "juridico",
            "descricao": "Solicitação entre setores",
        },
    )
    assert novo_protocolo.status_code == 201
    assert novo_protocolo.json()["departamento_origem_chave"] == "rh"
    assert client.post(
        "/protocolos",
        headers=rh,
        json={
            "departamento_origem_chave": "ti",
            "departamento_chave": "juridico",
            "descricao": "Tentativa de falsificar origem",
        },
    ).status_code == 403
    assert client.post(
        "/protocolos",
        headers=rh,
        json={"departamento_chave": "rh", "descricao": "Mesmo setor"},
    ).status_code == 400


def test_websocket_entrega_eventos_somente_do_setor(client, auth):
    rh = criar_usuario(
        client,
        auth,
        "ws-rh@example.com",
        papel="atendente",
        setor="rh",
    )
    ticket_response = client.post("/auth/ws-ticket", headers=rh, json={})
    assert ticket_response.status_code == 200

    with client.websocket_connect(f"/ws?ticket={ticket_response.json()['ticket']}") as ws:
        protocolo_juridico = client.post(
            "/protocolos",
            headers=auth,
            json={
                "departamento_origem_chave": "ti",
                "departamento_chave": "juridico",
                "descricao": "Evento de outro setor",
            },
        )
        assert protocolo_juridico.status_code == 201

        protocolo_rh = client.post(
            "/protocolos",
            headers=auth,
            json={
                "departamento_origem_chave": "juridico",
                "departamento_chave": "rh",
                "descricao": "Evento do próprio setor",
            },
        )
        assert protocolo_rh.status_code == 201
        evento = ws.receive_json()

    assert evento["departamento"] == "rh"
    assert evento["protocolo"] == protocolo_rh.json()["numero"]
    ticket_origem = client.post("/auth/ws-ticket", headers=rh, json={}).json()["ticket"]
    with client.websocket_connect(f"/ws?ticket={ticket_origem}") as ws:
        protocolo_origem_rh = client.post(
            "/protocolos",
            headers=auth,
            json={
                "departamento_origem_chave": "rh",
                "departamento_chave": "suporte",
                "descricao": "Evento originado no RH",
            },
        )
        assert protocolo_origem_rh.status_code == 201
        assert ws.receive_json()["protocolo"] == protocolo_origem_rh.json()["numero"]


def test_setores_participantes_veem_protocolo_e_apenas_destino_atualiza(client, auth):
    origem = criar_usuario(
        client,
        auth,
        "origem-rh@example.com",
        papel="atendente",
        setor="rh",
    )
    destino = criar_usuario(
        client,
        auth,
        "destino-juridico@example.com",
        papel="atendente",
        setor="juridico",
    )
    protocolo = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": "rh",
            "departamento_chave": "juridico",
            "descricao": "Solicitação entre RH e Jurídico",
        },
    ).json()

    for participante in (origem, destino):
        assert client.get(
            f"/protocolos/{protocolo['numero']}",
            headers=participante,
        ).status_code == 200

    assert client.patch(
        f"/protocolos/{protocolo['numero']}",
        headers=origem,
        json={"status": "Em andamento"},
    ).status_code == 403
    comentario = client.post(
        f"/protocolos/{protocolo['numero']}/comentarios",
        headers=origem,
        json={"comentario": "Análise inicial do RH"},
    )
    assert comentario.status_code == 201
    assert client.patch(
        f"/protocolos/{protocolo['numero']}",
        headers=destino,
        json={"status": "Em andamento"},
    ).status_code == 200


def test_usuario_sem_setor_nao_consulta_protocolos(client, auth):
    user = criar_usuario(
        client,
        auth,
        "sem-setor@example.com",
        papel="atendente",
    )
    response = client.get("/protocolos", headers=user)

    assert response.status_code == 200
    assert response.json() == []
    assert response.headers["X-Total-Count"] == "0"


def test_atribuicao_de_protocolos_e_filtro_meus_protocolos(client, auth):
    titular = criar_usuario(
        client,
        auth,
        "atendente-titular@example.com",
        papel="atendente",
        setor="rh",
    )
    outro_usuario = criar_usuario(
        client,
        auth,
        "atendente-outro@example.com",
        papel="atendente",
        setor="rh",
    )
    titular_response = client.post(
        "/atendentes",
        headers=auth,
        json={
            "nome": "Atendente Titular",
            "email": "atendente-titular@example.com",
            "departamento_chave": "rh",
        },
    )
    outro_response = client.post(
        "/atendentes",
        headers=auth,
        json={
            "nome": "Outro Atendente",
            "email": "atendente-outro@example.com",
            "departamento_chave": "rh",
        },
    )
    juridico_response = client.post(
        "/atendentes",
        headers=auth,
        json={
            "nome": "Atendente Jurídico",
            "email": "atendente-juridico@example.com",
            "departamento_chave": "juridico",
        },
    )
    assert titular_response.status_code == outro_response.status_code == 201
    assert juridico_response.status_code == 201
    titular_id = titular_response.json()["id"]

    protocolo = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": "suporte",
            "departamento_chave": "rh",
            "descricao": "Protocolo para atribuição",
        },
    ).json()
    disponiveis = client.get(
        "/protocolos/atendentes-disponiveis?departamento=rh",
        headers=titular,
    )
    assert disponiveis.status_code == 200
    assert {item["id"] for item in disponiveis.json()} >= {titular_id}
    assert client.get(
        "/protocolos/atendentes-disponiveis?departamento=juridico",
        headers=titular,
    ).status_code == 403

    atribuicao_invalida = client.patch(
        f"/protocolos/{protocolo['numero']}",
        headers=auth,
        json={"assigned_atendente_id": juridico_response.json()["id"]},
    )
    assert atribuicao_invalida.status_code == 400

    atribuicao = client.patch(
        f"/protocolos/{protocolo['numero']}",
        headers=auth,
        json={"assigned_atendente_id": titular_id},
    )
    assert atribuicao.status_code == 200
    assert atribuicao.json()["assigned_atendente_id"] == titular_id
    assert atribuicao.json()["assigned_atendente_nome"] == "Atendente Titular"
    assert [
        item["numero"]
        for item in client.get("/protocolos?meus=true", headers=titular).json()
    ] == [protocolo["numero"]]
    assert client.get("/protocolos?meus=true", headers=outro_usuario).json() == []

    desatribuicao = client.patch(
        f"/protocolos/{protocolo['numero']}",
        headers=auth,
        json={"assigned_atendente_id": None},
    )
    assert desatribuicao.status_code == 200
    assert desatribuicao.json()["assigned_atendente_id"] is None
    assert desatribuicao.json()["assigned_atendente_nome"] is None
    assert client.get("/protocolos?meus=true", headers=titular).json() == []


def test_comentarios_internos_e_cancelamento_preservam_historico(client, auth):
    protocolo = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": "ti",
            "departamento_chave": "rh",
            "descricao": "Conteúdo privado",
        },
    ).json()

    comentario = client.post(
        f"/protocolos/{protocolo['numero']}/comentarios",
        headers=auth,
        json={"comentario": "  Aguardando retorno interno.  "},
    )
    assert comentario.status_code == 201
    assert comentario.json()["comentario"] == "Aguardando retorno interno."
    cancelamento = client.patch(
        f"/protocolos/{protocolo['numero']}",
        headers=auth,
        json={"status": "Cancelado"},
    )
    assert cancelamento.status_code == 200
    assert cancelamento.json()["status"] == "Cancelado"
    from sqlalchemy import select

    from app.db import database
    from app.db.models import Protocol, ProtocolHistory

    with database.SessionLocal() as db:
        eventos = list(db.scalars(
            select(ProtocolHistory)
            .where(ProtocolHistory.protocol_id == protocolo["id"])
            .order_by(ProtocolHistory.id)
        ))
        protocolo_salvo = db.scalar(
            select(Protocol).where(Protocol.numero == protocolo["numero"])
        )
    assert [evento.event for evento in eventos] == [
        "created",
        "comment",
        "status_changed",
    ]
    assert eventos[-1].details == {"de": "Aberto", "para": "Cancelado"}
    assert all(evento.actor_id == 1 for evento in eventos)
    assert "nome_solicitante" not in eventos[0].details
    assert protocolo_salvo is not None
    assert client.delete(
        f"/protocolos/{protocolo['numero']}",
        headers=auth,
    ).status_code == 405


def test_websocket_ticket_revalida_permissao_apos_emissao(client, auth):
    usuario_ti = criar_usuario(client, auth, "admin-ws-revalida@example.com", setor="ti")
    role = criar_role(client, usuario_ti, "role-ws-revalida", ["protocolos.read"])
    assert role.status_code == 201
    user = criar_usuario(
        client,
        auth,
        "ws-revalida@example.com",
        papel="role-ws-revalida",
        setor="rh",
    )
    ticket_response = client.post("/auth/ws-ticket", headers=user, json={})
    assert ticket_response.status_code == 200
    ticket = ticket_response.json()["ticket"]
    # Role permissions are resolved at connection time, not copied into the ticket.
    from app.db import database
    from app.db.models import Role

    with database.SessionLocal.begin() as db:
        role_obj = db.scalar(select(Role).where(Role.chave == "role-ws-revalida"))
        role_obj.permissoes = ["dashboard.read"]
    with pytest.raises(WebSocketDisconnect) as desconectado:
        with client.websocket_connect(f"/ws?ticket={ticket}"):
            pass
    assert desconectado.value.code == 4403
