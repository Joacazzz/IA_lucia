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


def test_cadastro_cria_usuario_pendente_e_exige_aprovacao_com_setor(client, auth):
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
    assert payload["pendente_aprovacao"] is True
    assert "access_token" not in payload
    assert payload["mensagem"]

    user = payload["user"]
    assert user["nome"] == "Maria Silva"
    assert user["sobrenome"] == "Silva"
    assert user["email"] == "maria.silva@example.com"
    assert user["telefone"] == "11987654321"
    assert user["cpf"] == "52998224725"
    assert user["papel"] == expected_role.chave
    assert user["departamento_chave"] is None
    assert user["ativo"] is False
    assert user["pendente_aprovacao"] is True

    # Senha errada continua retornando 401 (sem enumerar conta pendente)
    bad_login = client.post(
        "/auth/login",
        json={"email": "maria.silva@example.com", "password": "senha-errada-qualquer"},
    )
    assert bad_login.status_code == 401

    # Senha correta enquanto pendente retorna 403 explicando aguardo de aprovação
    pending_login = client.post(
        "/auth/login",
        json={"email": "maria.silva@example.com", "password": "senha-segura-123"},
    )
    assert pending_login.status_code == 403
    assert "aprovação" in pending_login.json()["detail"].lower()

    # Ativar via PATCH sem definir setor deve ser bloqueado (400)
    patch_no_dept = client.patch(
        f"/usuarios/{user['id']}",
        headers=auth,
        json={"ativo": True},
    )
    assert patch_no_dept.status_code == 400

    # Aprovar com setor inexistente deve falhar (400)
    approve_bad_dept = client.post(
        f"/usuarios/{user['id']}/aprovar",
        headers=auth,
        json={"departamento_chave": "setor-inexistente"},
    )
    assert approve_bad_dept.status_code == 400

    # Aprovar definindo o setor libera a conta
    approved = client.post(
        f"/usuarios/{user['id']}/aprovar",
        headers=auth,
        json={"departamento_chave": "rh", "papel": "operator"},
    )
    assert approved.status_code == 200, approved.text
    approved_user = approved.json()
    assert approved_user["ativo"] is True
    assert approved_user["pendente_aprovacao"] is False
    assert approved_user["departamento_chave"] == "rh"
    assert approved_user["papel"] == "operator"

    # Agora o login e /auth/me funcionam normalmente
    login = client.post(
        "/auth/login",
        json={"email": "maria.silva@example.com", "password": "senha-segura-123"},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["cpf"] == "52998224725"
    assert me.json()["departamento_chave"] == "rh"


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
        assert user["ativo"] is False
        assert user["pendente_aprovacao"] is True
    finally:
        with database.SessionLocal.begin() as db:
            created_role = db.scalar(
                select(Role).where(Role.chave == "visitante-minimo")
            )
            if created_role:
                created_role.ativo = False


def test_admin_aprova_pendente_respeitando_teto_de_promocao(client, auth):
    # Cria uma conta ADMIN
    admin_res = client.post(
        "/usuarios",
        headers=auth,
        json={
            "nome": "Admin Aprovador",
            "email": "admin.aprovador@example.com",
            "senha": "senha-segura-123",
            "papel": "admin",
            "departamento_chave": "ti",
        },
    )
    assert admin_res.status_code == 201, admin_res.text
    admin_tok = client.post(
        "/auth/login",
        json={"email": "admin.aprovador@example.com", "password": "senha-segura-123"},
    ).json()["access_token"]
    h_admin = {"Authorization": f"Bearer {admin_tok}"}

    # Novo auto-cadastro pendente
    signup = client.post(
        "/auth/cadastro",
        json={
            "nome": "Pedro",
            "sobrenome": "Alves",
            "email": "pedro.alves@example.com",
            "telefone": "(11) 97777-6666",
            "cpf": "390.533.447-05",
            "senha": "senha-segura-123",
        },
    )
    assert signup.status_code == 201, signup.text
    pending_id = signup.json()["user"]["id"]

    # ADMIN não pode aprovar promovendo para ADMIN ou MASTER (403)
    assert client.post(
        f"/usuarios/{pending_id}/aprovar",
        headers=h_admin,
        json={"departamento_chave": "ti", "papel": "admin"},
    ).status_code == 403
    assert client.post(
        f"/usuarios/{pending_id}/aprovar",
        headers=h_admin,
        json={"departamento_chave": "ti", "papel": "master"},
    ).status_code == 403

    # ADMIN pode aprovar como OPERATOR definindo o setor
    ok = client.post(
        f"/usuarios/{pending_id}/aprovar",
        headers=h_admin,
        json={"departamento_chave": "ti", "papel": "operator"},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["ativo"] is True
    assert ok.json()["pendente_aprovacao"] is False
    assert ok.json()["departamento_chave"] == "ti"
    assert ok.json()["papel"] == "operator"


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
