from app.core.security import create_token, hash_password
from app.db import database
from app.db.documents import utcnow
from app.db.models import User


def _criar_e_logar(client, auth, email, *, papel="atendente", setor="rh"):
    r = client.post(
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
    assert r.status_code == 201, r.text
    user = r.json()
    tok = client.post(
        "/auth/login",
        json={"email": email, "password": "senha-segura-123"},
    ).json()["access_token"]
    return user, {"Authorization": f"Bearer {tok}"}


def test_memoria_curto_vs_longo_prazo_websocket_e_consolidacao(client, auth):
    # 1. Memória de curto prazo via HTTP
    st = client.post(
        "/memoria/curto-prazo",
        headers=auth,
        json={
            "scope_type": "usuario",
            "role": "user",
            "conteudo": "Decidimos padronizar o fluxo de auditoria financeira trimestral.",
        },
    )
    assert st.status_code == 201, st.text
    assert st.json()["canal"] == "http"

    # 2. Memória efêmera também funciona via WebSocket autenticado
    ticket = client.post("/auth/ws-ticket", headers=auth, json={}).json()["ticket"]
    with client.websocket_connect(f"/ws?ticket={ticket}") as ws:
        ws.send_json({
            "tipo": "contexto_curto",
            "scope_type": "usuario",
            "conteudo": "Falta confirmar o cronograma de entregas da auditoria.",
        })
        ack = ws.receive_json()
        assert ack["tipo"] == "contexto_curto_salvo"
        assert ack["scope_type"] == "usuario"

    curto = client.get("/memoria/curto-prazo?scope_type=usuario", headers=auth).json()
    assert len(curto) >= 2
    assert any(item["canal"] == "websocket" for item in curto)

    # Ainda não existe na memória de longo prazo antes de consolidar
    busca_antes = client.post(
        "/memoria/buscar",
        headers=auth,
        json={"query": "auditoria financeira trimestral", "scope_type": "usuario"},
    ).json()
    assert not any("auditoria financeira trimestral" in hit["memoria"]["conteudo"] for hit in busca_antes)

    # 3. Consolidar curto -> longo prazo (com embedding) e limpar curto prazo
    consolidada = client.post(
        "/memoria/consolidar",
        headers=auth,
        json={
            "scope_type": "usuario",
            "categoria": "decisao",
            "titulo": "Padrão de auditoria financeira",
            "limpar_curto_prazo": True,
        },
    )
    assert consolidada.status_code == 201, consolidada.text
    assert consolidada.json()["categoria"] == "decisao"

    assert client.get("/memoria/curto-prazo?scope_type=usuario", headers=auth).json() == []

    busca_depois = client.post(
        "/memoria/buscar",
        headers=auth,
        json={"query": "auditoria financeira trimestral", "scope_type": "usuario"},
    )
    assert busca_depois.status_code == 200
    hits = busca_depois.json()
    assert len(hits) >= 1
    assert hits[0]["memoria"]["id"] == consolidada.json()["id"]
    assert hits[0]["similaridade"] > 0.2


def test_isolamento_rigoroso_por_tenant_usuario_departamento_e_protocolo(client, auth):
    rh_user, rh_headers = _criar_e_logar(client, auth, "mem-rh@example.com", setor="rh")
    fin_user, fin_headers = _criar_e_logar(client, auth, "mem-fin@example.com", setor="financeiro")

    # 1. Memória privada de usuário: nem o admin do mesmo tenant pode ler ou encontrar em busca semântica
    priv = client.post(
        "/memoria/longo-prazo",
        headers=rh_headers,
        json={
            "scope_type": "usuario",
            "categoria": "preferencia",
            "titulo": "Segredo privado RH",
            "conteudo": "Chave exclusiva xyzprivate991 do usuário RH.",
        },
    )
    assert priv.status_code == 201, priv.text
    priv_id = priv.json()["id"]

    # Admin do mesmo tenant NÃO vê memória privada do usuário RH
    admin_busca_priv = client.post(
        "/memoria/buscar",
        headers=auth,
        json={"query": "xyzprivate991 segredo privado"},
    ).json()
    assert all(hit["memoria"]["id"] != priv_id for hit in admin_busca_priv)

    # Outro usuário tentando forçar scope_id privado recebe 403
    assert client.get(
        f"/memoria/curto-prazo?scope_type=usuario&scope_id={rh_user['id']}",
        headers=fin_headers,
    ).status_code == 403

    # 2. Isolamento por departamento e protocolo
    depto_mem = client.post(
        "/memoria/longo-prazo",
        headers=rh_headers,
        json={
            "scope_type": "departamento",
            "scope_id": "rh",
            "categoria": "fato",
            "titulo": "Política interna de férias RH",
            "conteudo": "Regra sigilosa rhpolicy772 aplicável apenas ao setor de RH.",
        },
    )
    assert depto_mem.status_code == 201, depto_mem.text
    depto_mem_id = depto_mem.json()["id"]

    proto_rh = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": "suporte",
            "departamento_chave": "rh",
            "descricao": "Protocolo exclusivo do RH para memória",
        },
    ).json()
    proto_mem = client.post(
        "/memoria/longo-prazo",
        headers=rh_headers,
        json={
            "scope_type": "protocolo",
            "scope_id": proto_rh["numero"],
            "categoria": "decisao",
            "titulo": "Decisão no protocolo RH",
            "conteudo": "Termo confidencial protoprivate883 restrito ao protocolo.",
        },
    )
    assert proto_mem.status_code == 201, proto_mem.text
    proto_mem_id = proto_mem.json()["id"]

    # Financeiro NÃO encontra nem a memória de departamento do RH nem a do protocolo do RH
    fin_busca = client.post(
        "/memoria/buscar",
        headers=fin_headers,
        json={"query": "rhpolicy772 protoprivate883"},
    ).json()
    fin_ids = {hit["memoria"]["id"] for hit in fin_busca}
    assert depto_mem_id not in fin_ids
    assert proto_mem_id not in fin_ids

    # Acesso direto bloqueado
    assert client.get(
        "/memoria/curto-prazo?scope_type=departamento&scope_id=rh",
        headers=fin_headers,
    ).status_code == 403
    assert client.get(
        f"/memoria/contexto?scope_type=protocolo&scope_id={proto_rh['numero']}",
        headers=fin_headers,
    ).status_code == 404

    # 3. Isolamento rigoroso por Tenant (nem Admin de outro tenant vê dados do tenant default!)
    with database.SessionLocal.begin() as db:
        tenant_b_admin = User(
            nome="Admin Tenant Beta",
            email="admin-tenant-beta@example.com",
            senha_hash=hash_password("senha-segura-123"),
            papel="admin",
            tenant_key="tenant-beta",
            ativo=True,
            criado_em=utcnow(),
        )
        db.add(tenant_b_admin)

    login_beta = client.post(
        "/auth/login",
        json={"email": "admin-tenant-beta@example.com", "password": "senha-segura-123"},
    )
    assert login_beta.status_code == 200
    assert login_beta.json()["user"]["tenant_key"] == "tenant-beta"
    beta_headers = {"Authorization": f"Bearer {login_beta.json()['access_token']}"}

    # Admin do tenant-beta não vê memórias, snapshots nem protocolos do tenant default
    beta_busca = client.post(
        "/memoria/buscar",
        headers=beta_headers,
        json={"query": "rhpolicy772 protoprivate883 auditoria"},
    ).json()
    assert beta_busca == []
    assert client.get("/memoria/longo-prazo", headers=beta_headers).json() == []
    assert client.get("/memoria/snapshots", headers=beta_headers).json() == []
    assert client.get("/protocolos", headers=beta_headers).json() == []

    # JWT com tenant adulterado é rejeitado com 401
    forged_token = create_token("admin-tenant-beta@example.com", "admin", 0, tenant_key="default")
    assert client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {forged_token}"},
    ).status_code == 401


def test_resumo_automatico_de_sessoes_pausadas_e_encerradas(client, auth):
    proto = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": "suporte",
            "departamento_chave": "rh",
            "descricao": "Fluxo longo para snapshot automático",
        },
    ).json()
    numero = proto["numero"]

    # Adiciona contexto efêmero antes de pausar
    assert client.post(
        "/memoria/curto-prazo",
        headers=auth,
        json={
            "scope_type": "protocolo",
            "scope_id": numero,
            "conteudo": "Decidido validar o documento fiscal antes de aprovar; falta comprovante assinado.",
        },
    ).status_code == 201

    # Pausar protocolo (BLOQUEADO) gera snapshot automático com gatilho='pausado'
    pausado = client.post(
        f"/protocolos/{numero}/transicoes",
        headers=auth,
        json={"para_estado": "BLOQUEADO", "motivo": "Aguardando assinatura da diretoria"},
    )
    assert pausado.status_code == 200

    snaps_pausa = client.get(
        f"/memoria/snapshots?protocolo_numero={numero}",
        headers=auth,
    ).json()
    assert len(snaps_pausa) >= 1
    snap_p = snaps_pausa[0]
    assert snap_p["gatilho"] == "pausado"
    assert snap_p["estado_workflow"] == "BLOQUEADO"
    assert any("BLOQUEADO" in d for d in snap_p["decisoes"])
    assert any("assinatura da diretoria" in p for p in snap_p["pendencias"])
    assert len(snap_p["proximos_passos"]) >= 1

    # Retomar (BLOQUEADO -> EM_EXECUCAO) e encerrar (CONCLUIDO) gera snapshot automático 'encerrado'
    assert client.post(
        f"/protocolos/{numero}/transicoes",
        headers=auth,
        json={"para_estado": "EM_EXECUCAO"},
    ).status_code == 200
    assert client.post(
        f"/protocolos/{numero}/transicoes",
        headers=auth,
        json={"para_estado": "CONCLUIDO"},
    ).status_code == 200

    # Recuperação rápida de contexto retorna o último snapshot + memórias consolidadas
    contexto = client.get(
        f"/memoria/contexto?scope_type=protocolo&scope_id={numero}&q=assinatura",
        headers=auth,
    )
    assert contexto.status_code == 200, contexto.text
    ctx = contexto.json()
    assert ctx["ultimo_snapshot"]["gatilho"] == "encerrado"
    assert ctx["ultimo_snapshot"]["estado_workflow"] == "CONCLUIDO"
    assert len(ctx["longo_prazo"]) >= 1

    # Snapshot manual de sessão de usuário também funciona e limpa curto prazo
    assert client.post(
        "/memoria/curto-prazo",
        headers=auth,
        json={
            "scope_type": "usuario",
            "conteudo": "Decidido migrar dashboard na sexta; pendente revisar permissões; próximo passo agendar deploy.",
        },
    ).status_code == 201
    manual = client.post(
        "/memoria/snapshots",
        headers=auth,
        json={"scope_type": "usuario", "gatilho": "manual", "limpar_curto_prazo": True},
    )
    assert manual.status_code == 201, manual.text
    assert manual.json()["gatilho"] == "manual"
    assert len(manual.json()["decisoes"]) >= 1
    assert client.get("/memoria/curto-prazo?scope_type=usuario", headers=auth).json() == []
