import uuid

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def _create_and_login(client, auth, *, nome, papel, departamento_chave, status_presenca="disponivel"):
    email = f"auto.{uuid.uuid4().hex[:8]}@lucia.com"
    senha = "senha-segura-123"
    created = client.post(
        "/usuarios",
        json={
            "nome": nome,
            "email": email,
            "senha": senha,
            "papel": papel,
            "departamento_chave": departamento_chave,
        },
        headers=auth,
    )
    assert created.status_code == 201, created.text
    user = created.json()
    tok = client.post("/auth/login", json={"email": email, "password": senha}).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    if status_presenca != "disponivel":
        upd = client.patch("/auth/me", json={"status_presenca": status_presenca}, headers=headers)
        assert upd.status_code == 200, upd.text
    return user, headers


def test_auto_assignment_least_load_respects_presence_roles_and_handoff(client, auth):
    dept_key = f"triagem_{uuid.uuid4().hex[:6]}"
    create_dept = client.post(
        "/departamentos",
        json={
            "chave": dept_key,
            "nome": "Triagem Automática",
            "icone": "⚖️",
            "auto_atribuicao": True,
        },
        headers=auth,
    )
    assert create_dept.status_code == 201, create_dept.text
    assert create_dept.json()["auto_atribuicao"] is True

    op_a, h_op_a = _create_and_login(
        client, auth, nome="Operador A", papel="operator", departamento_chave=dept_key, status_presenca="disponivel"
    )
    op_b, h_op_b = _create_and_login(
        client, auth, nome="Operador B", papel="operator", departamento_chave=dept_key, status_presenca="home_office"
    )
    op_busy, _ = _create_and_login(
        client, auth, nome="Operador Ocupado", papel="operator", departamento_chave=dept_key, status_presenca="em_reuniao"
    )
    regular_user, _ = _create_and_login(
        client, auth, nome="Usuario Comum", papel="user", departamento_chave=dept_key, status_presenca="disponivel"
    )

    # 1º e 2º protocolos devem ser distribuídos 1 para Op A e 1 para Op B (nunca para op_busy nem regular_user).
    p1 = client.post(
        "/protocolos",
        json={
            "departamento_origem_chave": "rh",
            "departamento_chave": dept_key,
            "descricao": "Auto-atribuição #1",
        },
        headers=auth,
    )
    assert p1.status_code == 201, p1.text
    p1_data = p1.json()

    p2 = client.post(
        "/protocolos",
        json={
            "departamento_origem_chave": "rh",
            "departamento_chave": dept_key,
            "descricao": "Auto-atribuição #2",
        },
        headers=auth,
    )
    assert p2.status_code == 201, p2.text
    p2_data = p2.json()

    assigned_ids = {p1_data["responsavel_user_id"], p2_data["responsavel_user_id"]}
    assert assigned_ids == {op_a["id"], op_b["id"]}
    assert op_busy["id"] not in assigned_ids
    assert regular_user["id"] not in assigned_ids

    # Histórico do p1 deve registrar atribuição automática e notificação para o operador.
    hist = client.get(f"/protocolos/{p1_data['numero']}/historico", headers=auth).json()
    auto_entry = next(item for item in hist if item["event"] == "assigned")
    assert auto_entry["trigger_type"] == "worker"
    assert auto_entry["trigger_source"] == "auto:least_load"

    first_headers = h_op_a if p1_data["responsavel_user_id"] == op_a["id"] else h_op_b
    notifs = client.get("/notificacoes?tipo=atribuido_voce", headers=first_headers).json()["items"]
    assert any(n["protocolo_numero"] == p1_data["numero"] for n in notifs)

    # Op A conclui seu protocolo -> fica com carga 0 vs carga 1 de Op B -> próximo (via handoff!) vai para Op A!
    proto_of_a = p1_data if p1_data["responsavel_user_id"] == op_a["id"] else p2_data
    assert client.post(
        f"/protocolos/{proto_of_a['numero']}/transicoes",
        json={"para_estado": "CONCLUIDO"},
        headers=h_op_a,
    ).status_code == 200

    p_handoff = client.post(
        "/protocolos",
        json={
            "departamento_origem_chave": "suporte",
            "departamento_chave": "rh",
            "departamento_proximo_chave": dept_key,
            "descricao": "Protocolo com handoff para setor automático",
        },
        headers=auth,
    ).json()
    assert p_handoff["responsavel_user_id"] is None  # RH tem auto_atribuicao=False

    res_handoff = client.post(
        f"/protocolos/{p_handoff['numero']}/transicoes",
        json={"para_estado": "CONCLUIDO"},
        headers=auth,
    )
    assert res_handoff.status_code == 200, res_handoff.text
    handed = res_handoff.json()["protocolo"]
    assert handed["departamento_chave"] == dept_key
    assert handed["responsavel_user_id"] == op_a["id"]

    # Desativando auto_atribuicao, novos protocolos voltam a abrir sem responsável.
    assert client.patch(
        f"/departamentos/{dept_key}",
        json={"auto_atribuicao": False},
        headers=auth,
    ).status_code == 200
    p_manual = client.post(
        "/protocolos",
        json={
            "departamento_origem_chave": "rh",
            "departamento_chave": dept_key,
            "descricao": "Protocolo após desativar auto-atribuição",
        },
        headers=auth,
    ).json()
    assert p_manual["responsavel_user_id"] is None


def test_csat_rating_flow_permissions_and_dashboard_metrics(client, auth):
    requester, h_req = _create_and_login(
        client, auth, nome="Solicitante CSAT", papel="user", departamento_chave="rh"
    )
    operator, h_op = _create_and_login(
        client, auth, nome="Operador CSAT", papel="operator", departamento_chave="ti"
    )

    p = client.post(
        "/protocolos",
        json={
            "departamento_origem_chave": "rh",
            "departamento_chave": "ti",
            "descricao": f"Solicitação para CSAT {uuid.uuid4().hex[:6]}",
        },
        headers=h_req,
    )
    assert p.status_code == 201, p.text
    numero = p.json()["numero"]

    # Não pode avaliar protocolo ainda aberto (409).
    assert client.post(
        f"/protocolos/{numero}/avaliacao",
        json={"nota": 5, "comentario": "Cedo demais"},
        headers=h_req,
    ).status_code == 409

    # Operador assume e conclui o protocolo.
    assert client.patch(
        f"/protocolos/{numero}",
        json={"responsavel_user_id": operator["id"]},
        headers=h_op,
    ).status_code == 200
    assert client.post(
        f"/protocolos/{numero}/transicoes",
        json={"para_estado": "CONCLUIDO"},
        headers=h_op,
    ).status_code == 200

    # Operador não pode avaliar protocolo aberto por outro solicitante (403).
    assert client.post(
        f"/protocolos/{numero}/avaliacao",
        json={"nota": 5},
        headers=h_op,
    ).status_code == 403

    # Nota fora de 1..5 é rejeitada (422).
    assert client.post(
        f"/protocolos/{numero}/avaliacao",
        json={"nota": 6},
        headers=h_req,
    ).status_code == 422

    # Solicitante avalia com sucesso.
    rated = client.post(
        f"/protocolos/{numero}/avaliacao",
        json={"nota": 5, "comentario": "Atendimento muito ágil!"},
        headers=h_req,
    )
    assert rated.status_code == 200, rated.text
    rated_data = rated.json()
    assert rated_data["csat_nota"] == 5
    assert rated_data["csat_comentario"] == "Atendimento muito ágil!"
    assert rated_data["csat_avaliado_em"] is not None

    # Segunda avaliação no mesmo protocolo falha (409).
    assert client.post(
        f"/protocolos/{numero}/avaliacao",
        json={"nota": 4},
        headers=h_req,
    ).status_code == 409

    # Histórico registra csat_submitted e operador recebe notificação csat_avaliacao.
    hist = client.get(f"/protocolos/{numero}/historico", headers=h_req).json()
    csat_entry = next(item for item in hist if item["event"] == "csat_submitted")
    assert csat_entry["details"]["nota"] == 5
    assert csat_entry["comentario"] == "Atendimento muito ágil!"

    op_notifs = client.get("/notificacoes?tipo=csat_avaliacao", headers=h_op).json()["items"]
    assert any(n["protocolo_numero"] == numero for n in op_notifs)

    # Protocolo cancelado não pode ser avaliado (409).
    p_cancel = client.post(
        "/protocolos",
        json={
            "departamento_origem_chave": "rh",
            "departamento_chave": "ti",
            "descricao": "Será cancelado",
        },
        headers=h_req,
    ).json()
    assert client.patch(
        f"/protocolos/{p_cancel['numero']}",
        json={"status": "Cancelado"},
        headers=h_op,
    ).status_code == 200
    assert client.post(
        f"/protocolos/{p_cancel['numero']}/avaliacao",
        json={"nota": 2},
        headers=h_req,
    ).status_code == 409

    # Dashboard expõe métricas CSAT consolidadas e por setor.
    resumo = client.get("/dashboard/resumo", headers=auth)
    assert resumo.status_code == 200, resumo.text
    data = resumo.json()
    assert data["csat_total_avaliacoes"] >= 1
    assert data["csat_media"] is not None
    assert 1.0 <= data["csat_media"] <= 5.0
    assert data["csat_taxa_satisfacao"] is not None
    assert "ti" in data["csat_por_departamento"]


def test_alembic_migration_0019_upgrade_and_downgrade(tmp_path):
    db_file = tmp_path / "migration_0019.db"
    engine = create_engine(f"sqlite:///{db_file}")

    cfg = Config("alembic.ini")
    with engine.begin() as connection:
        cfg.attributes["connection"] = connection
        command.upgrade(cfg, "0019_auto_assign_and_csat")
        insp = inspect(connection)
        assert "auto_atribuicao" in {c["name"] for c in insp.get_columns("departamentos")}
        proto_cols = {c["name"] for c in insp.get_columns("protocolos")}
        assert {"csat_nota", "csat_comentario", "csat_avaliado_em", "csat_avaliado_por_user_id"} <= proto_cols

        command.downgrade(cfg, "0018_sla_pause")
        insp = inspect(connection)
        assert "auto_atribuicao" not in {c["name"] for c in insp.get_columns("departamentos")}
        assert "csat_nota" not in {c["name"] for c in insp.get_columns("protocolos")}

        command.upgrade(cfg, "0019_auto_assign_and_csat")
        insp = inspect(connection)
        assert "auto_atribuicao" in {c["name"] for c in insp.get_columns("departamentos")}
        assert "csat_nota" in {c["name"] for c in insp.get_columns("protocolos")}

    engine.dispose()
