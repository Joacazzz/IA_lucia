import uuid

from app.services.sla_worker import dispatch_webhook


def _criar_e_logar(client, auth, *, papel, setor=None):
    email = f"sec.{uuid.uuid4().hex[:8]}@lucia.com"
    senha = "sec-password-123"
    r = client.post(
        "/usuarios",
        json={
            "nome": f"Sec {papel}",
            "email": email,
            "senha": senha,
            "papel": papel,
            "departamento_chave": setor,
        },
        headers=auth,
    )
    assert r.status_code == 201, r.text
    tok = client.post("/auth/login", json={"email": email, "password": senha}).json()["access_token"]
    return r.json(), {"Authorization": f"Bearer {tok}"}


def test_security_headers_present_on_api_responses(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "DENY"
    assert "frame-ancestors 'none'" in (res.headers.get("content-security-policy") or "")


def test_sqli_payloads_em_filtros_sao_tratados_como_texto_literal(client, auth):
    payload = "' OR 1=1; DROP TABLE usuarios; --"
    assert client.get("/protocolos", params={"q": payload}, headers=auth).status_code == 200
    assert client.get("/chat/contacts", params={"q": payload}, headers=auth).status_code == 200
    # Tabela usuarios continua íntegra
    assert client.get("/usuarios", headers=auth).status_code == 200


def test_ssrf_webhook_rejeita_url_nao_configurada():
    # URLs internas/arbitrárias (ex.: metadata cloud) nunca são chamadas
    assert dispatch_webhook("http://169.254.169.254/latest/meta-data/", {"ping": 1}) is False
    assert dispatch_webhook("http://127.0.0.1:5432/", {"ping": 1}) is False


def test_admin_ti_nao_pode_criar_role_com_permissoes_exclusivas_master(client, auth):
    _, h_admin_ti = _criar_e_logar(client, auth, papel="admin", setor="ti")
    res = client.post(
        "/roles",
        json={
            "chave": f"escalada-{uuid.uuid4().hex[:6]}",
            "nome": "Tentativa Escalada",
            "descricao": "Nao deve passar",
            "permissoes": ["users:manage_all", "memory:audit"],
        },
        headers=h_admin_ti,
    )
    assert res.status_code == 403, res.text


def test_mencionaveis_nao_expoem_cpf_nem_telefone(client, auth):
    p = client.post(
        "/protocolos",
        json={
            "departamento_origem_chave": "ti",
            "departamento_chave": "rh",
            "descricao": "Teste privacidade mencionáveis",
        },
        headers=auth,
    ).json()
    res = client.get(f"/protocolos/{p['numero']}/mencionaveis", headers=auth)
    assert res.status_code == 200, res.text
    for item in res.json():
        assert "cpf" not in item
        assert "telefone" not in item
        assert "permissoes" not in item
