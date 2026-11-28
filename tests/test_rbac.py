import pytest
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
            "nome_solicitante": "Leitor",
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
    token = usuario["Authorization"].split(" ", 1)[1]
    with pytest.raises(WebSocketDisconnect) as desconectado:
        with client.websocket_connect(f"/ws?token={token}"):
            pass
    assert desconectado.value.code == 4403
