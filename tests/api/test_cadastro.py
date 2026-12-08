from types import SimpleNamespace

from sqlalchemy import select

from app.core.rbac import ROLE_DEFAULTS, get_lowest_permission_role
from app.db import database
from app.db.models import Role


def _role(chave: str, permissoes: list[str], ativo: bool = True):
    return SimpleNamespace(chave=chave, permissoes=permissoes, ativo=ativo)


def test_get_lowest_permission_role_seleciona_menor_permissao():
    admin = _role("admin", ROLE_DEFAULTS["admin"]["permissoes"])
    atendente = _role("atendente", ROLE_DEFAULTS["atendente"]["permissoes"])
    assert get_lowest_permission_role([admin, atendente]).chave == "atendente"

    leitor = _role("leitor", ["protocolos.read"])
    assert get_lowest_permission_role([admin, atendente, leitor]).chave == "leitor"

    visitante = _role("visitante", [])
    assert get_lowest_permission_role([admin, atendente, leitor, visitante]).chave == "visitante"

    visitante_inativo = _role("visitante-inativo", [], ativo=False)
    assert get_lowest_permission_role([admin, atendente, visitante_inativo]).chave == "atendente"

    gestor_usuarios = _role("gestor-usuarios", ["usuarios.create"])
    assert get_lowest_permission_role([admin, atendente, gestor_usuarios]).chave == "atendente"


def test_cadastro_cria_usuario_e_herda_role_com_menor_permissao(client):
    with database.SessionLocal() as db:
        expected_role = get_lowest_permission_role(
            list(db.scalars(select(Role).where(Role.ativo.is_(True))))
        )
    assert expected_role is not None
    assert expected_role.chave != "admin"

    response = client.post(
        "/auth/cadastro",
        json={
            "nome": "  Maria  ",
            "sobrenome": "  Silva  ",
            "email": "  Maria.Silva@Example.com  ",
            "telefone": "(11) 98765-4321",
            "cpf": "529.982.247-25",
            "senha": "senha-segura-123",
            "papel": "admin",  # deve ser ignorado
        },
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["token_type"] == "bearer"
    assert payload["access_token"]

    user = payload["user"]
    assert user["nome"] == "Maria Silva"
    assert user["sobrenome"] == "Silva"
    assert user["email"] == "maria.silva@example.com"
    assert user["telefone"] == "11987654321"
    assert user["cpf"] == "52998224725"
    assert user["papel"] == expected_role.chave
    assert user["departamento_chave"] is None
    assert user["ativo"] is True

    me = client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {payload['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["cpf"] == "52998224725"

    login = client.post(
        "/auth/login",
        json={"email": "maria.silva@example.com", "password": "senha-segura-123"},
    )
    assert login.status_code == 200


def test_cadastro_rejeita_duplicados_e_dados_invalidos(client):
    # E-mail duplicado
    dup_email = client.post(
        "/auth/cadastro",
        json={
            "nome": "Outra",
            "sobrenome": "Pessoa",
            "email": "maria.silva@example.com",
            "telefone": "11999998888",
            "cpf": "11144477735",
            "senha": "senha-segura-123",
        },
    )
    assert dup_email.status_code == 409

    # CPF duplicado (mesmo sem pontuação)
    dup_cpf = client.post(
        "/auth/cadastro",
        json={
            "nome": "Outra",
            "sobrenome": "Pessoa",
            "email": "outra.pessoa@example.com",
            "telefone": "11999998888",
            "cpf": "52998224725",
            "senha": "senha-segura-123",
        },
    )
    assert dup_cpf.status_code == 409

    # CPF inválido
    bad_cpf = client.post(
        "/auth/cadastro",
        json={
            "nome": "Joao",
            "sobrenome": "Souza",
            "email": "joao.badcpf@example.com",
            "telefone": "11999998888",
            "cpf": "111.111.111-11",
            "senha": "senha-segura-123",
        },
    )
    assert bad_cpf.status_code == 422

    # Telefone inválido
    bad_phone = client.post(
        "/auth/cadastro",
        json={
            "nome": "Joao",
            "sobrenome": "Souza",
            "email": "joao.badphone@example.com",
            "telefone": "12345",
            "cpf": "11144477735",
            "senha": "senha-segura-123",
        },
    )
    assert bad_phone.status_code == 422


def test_cadastro_acompanha_nova_role_com_menor_permissao(client):
    with database.SessionLocal.begin() as db:
        role = Role(
            chave="visitante-minimo",
            nome="Visitante Mínimo",
            descricao="Role sem permissões para teste de cadastro",
            permissoes=[],
            ativo=True,
            sistema=False,
        )
        db.add(role)

    try:
        response = client.post(
            "/auth/cadastro",
            json={
                "nome": "Carlos",
                "sobrenome": "Oliveira",
                "email": "carlos.oliveira@example.com",
                "telefone": "(21) 3333-4444",
                "cpf": "123.456.789-09",
                "senha": "senha-segura-123",
            },
        )
        assert response.status_code == 201, response.text
        user = response.json()["user"]
        assert user["papel"] == "visitante-minimo"
        assert user["permissoes"] == []
    finally:
        with database.SessionLocal.begin() as db:
            created_role = db.scalar(
                select(Role).where(Role.chave == "visitante-minimo")
            )
            if created_role:
                created_role.ativo = False


def test_editar_perfil_foto_status_e_setor(client, auth):
    created = client.post(
        "/usuarios",
        headers=auth,
        json={
            "nome": "Lucia Perfil",
            "email": "perfil-teste@example.com",
            "senha": "senha-segura-123",
            "papel": "operator",
            "departamento_chave": "ti",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["departamento_nome"] == "Tecnologia da Informacao"
    assert created.json()["departamento_icone"] == "💻"
    assert created.json()["status_presenca"] == "disponivel"

    tok = client.post(
        "/auth/login",
        json={"email": "perfil-teste@example.com", "password": "senha-segura-123"},
    ).json()["access_token"]
    user_headers = {"Authorization": f"Bearer {tok}"}

    # Atualiza foto válida (PNG data URL), nome, telefone e todos os status solicitados
    sample_png = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    for status in ("ausente", "volto_ja", "horario_almoco", "em_reuniao", "home_office", "disponivel"):
        resp = client.patch(
            "/auth/me",
            headers=user_headers,
            json={
                "nome": "Lucia Atualizada",
                "telefone": "(11) 91234-5678",
                "foto_perfil": sample_png,
                "status_presenca": status,
                "papel": "master",  # deve ser ignorado
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["nome"] == "Lucia Atualizada"
        assert data["telefone"] == "11912345678"
        assert data["foto_perfil"] == sample_png
        assert data["status_presenca"] == status
        assert data["papel"] == "operator"
        assert data["departamento_nome"] == "Tecnologia da Informacao"

    # Rejeita status inválido e foto insegura (XSS / SVG / javascript)
    assert client.patch(
        "/auth/me",
        headers=user_headers,
        json={"status_presenca": "status_inexistente"},
    ).status_code == 422
    assert client.patch(
        "/auth/me",
        headers=user_headers,
        json={"foto_perfil": "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4="},
    ).status_code == 422
    assert client.patch(
        "/auth/me",
        headers=user_headers,
        json={"foto_perfil": "javascript:alert(1)"},
    ).status_code == 422

    # Permite remover foto
    removed = client.patch(
        "/auth/me",
        headers=user_headers,
        json={"foto_perfil": None},
    )
    assert removed.status_code == 200
    assert removed.json()["foto_perfil"] is None
