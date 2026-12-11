import base64
import uuid

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

_VALID_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _create_and_login(client, auth, *, nome, papel="operator", departamento_chave="ti"):
    email = f"chat2.{uuid.uuid4().hex[:8]}@lucia.com"
    senha = "chat2-password-123"
    res = client.post(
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
    assert res.status_code == 201, res.text
    tok = client.post("/auth/login", json={"email": email, "password": senha}).json()["access_token"]
    return res.json(), {"Authorization": f"Bearer {tok}"}


def test_chat_v2_reply_edit_soft_delete_and_reactions(client, auth):
    u_a, h_a = _create_and_login(client, auth, nome="Alice Chat2", departamento_chave="ti")
    u_b, h_b = _create_and_login(client, auth, nome="Bruno Chat2", departamento_chave="rh")

    conv = client.post(f"/chat/direct/{u_b['id']}", headers=h_a).json()
    cid = conv["id"]

    # Mensagem original com anexo
    m1 = client.post(
        f"/chat/conversations/{cid}/messages",
        json={
            "content": "Segue o orçamento inicial",
            "anexos": [
                {
                    "nome_arquivo": "orcamento_q4.pdf",
                    "content_type": "application/pdf",
                    "conteudo_base64": base64.b64encode(_VALID_PDF).decode("ascii"),
                }
            ],
        },
        headers=h_a,
    )
    assert m1.status_code == 201, m1.text
    m1_data = m1.json()
    assert len(m1_data["anexos"]) == 1

    # Reply de B citando m1
    m2 = client.post(
        f"/chat/conversations/{cid}/messages",
        json={"content": "Recebido, vou revisar!", "reply_to_message_id": m1_data["id"]},
        headers=h_b,
    )
    assert m2.status_code == 201, m2.text
    m2_data = m2.json()
    assert m2_data["reply_to_message_id"] == m1_data["id"]
    assert m2_data["reply_to"]["sender_nome"] == "Alice Chat2"
    assert "orçamento inicial" in m2_data["reply_to"]["content"]
    assert m2_data["reply_to"]["anexos_count"] == 1

    # Reações: A reage 👍, B reage 👍, A remove 👍 (toggle)
    r1 = client.post(
        f"/chat/conversations/{cid}/messages/{m1_data['id']}/reactions",
        json={"emoji": "👍"},
        headers=h_a,
    )
    assert r1.status_code == 200
    assert r1.json() == [{"emoji": "👍", "count": 1, "reacted_by_me": True, "user_names": ["Alice Chat2"]}]

    r2 = client.post(
        f"/chat/conversations/{cid}/messages/{m1_data['id']}/reactions",
        json={"emoji": "👍"},
        headers=h_b,
    )
    assert r2.status_code == 200
    assert r2.json()[0]["count"] == 2
    assert r2.json()[0]["reacted_by_me"] is True

    r3 = client.post(
        f"/chat/conversations/{cid}/messages/{m1_data['id']}/reactions",
        json={"emoji": "👍"},
        headers=h_a,
    )
    assert r3.status_code == 200
    assert r3.json() == [{"emoji": "👍", "count": 1, "reacted_by_me": False, "user_names": ["Bruno Chat2"]}]

    # Edição: B não pode editar mensagem de A (403); A edita com sucesso
    assert client.patch(
        f"/chat/conversations/{cid}/messages/{m1_data['id']}",
        json={"content": "Tentativa indevida"},
        headers=h_b,
    ).status_code == 403

    edited = client.patch(
        f"/chat/conversations/{cid}/messages/{m1_data['id']}",
        json={"content": "Segue o orçamento revisado"},
        headers=h_a,
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["content"] == "Segue o orçamento revisado"
    assert edited.json()["edited_at"] is not None

    # Soft-delete: B (não-admin) não pode apagar mensagem de A (403); A apaga com sucesso
    assert client.delete(
        f"/chat/conversations/{cid}/messages/{m1_data['id']}",
        headers=h_b,
    ).status_code == 403

    deleted = client.delete(
        f"/chat/conversations/{cid}/messages/{m1_data['id']}",
        headers=h_a,
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted_at"] is not None
    assert deleted.json()["content"] == ""
    assert deleted.json()["anexos"] == []
    assert deleted.json()["reactions"] == []

    # Não pode editar nem reagir a mensagem apagada (409)
    assert client.patch(
        f"/chat/conversations/{cid}/messages/{m1_data['id']}",
        json={"content": "Depois de apagada"},
        headers=h_a,
    ).status_code == 409
    assert client.post(
        f"/chat/conversations/{cid}/messages/{m1_data['id']}/reactions",
        json={"emoji": "🔥"},
        headers=h_b,
    ).status_code == 409

    # Reply em m2 agora reflete que m1 foi apagada
    page = client.get(f"/chat/conversations/{cid}/messages", headers=h_b).json()
    m2_fetched = next(item for item in page["items"] if item["id"] == m2_data["id"])
    assert m2_fetched["reply_to"]["deleted"] is True
    assert m2_fetched["reply_to"]["content"] == ""


def test_chat_v2_search_attachments_and_read_receipts(client, auth):
    u_a, h_a = _create_and_login(client, auth, nome="Carla Busca", departamento_chave="ti")
    u_b, h_b = _create_and_login(client, auth, nome="Diego Busca", departamento_chave="rh")

    cid = client.post(f"/chat/direct/{u_b['id']}", headers=h_a).json()["id"]

    m_txt = client.post(
        f"/chat/conversations/{cid}/messages",
        json={"content": "Relatório financeiro aprovado"},
        headers=h_a,
    ).json()
    m_att = client.post(
        f"/chat/conversations/{cid}/messages",
        json={
            "content": "Veja o anexo",
            "anexos": [
                {
                    "nome_arquivo": "planilha_alpha.pdf",
                    "content_type": "application/pdf",
                    "conteudo_base64": base64.b64encode(_VALID_PDF).decode("ascii"),
                }
            ],
        },
        headers=h_a,
    ).json()

    # Busca por texto
    by_text = client.get(f"/chat/conversations/{cid}/messages?q=financeiro", headers=h_a).json()
    assert [m["id"] for m in by_text["items"]] == [m_txt["id"]]

    # Busca por nome de anexo
    by_filename = client.get(f"/chat/conversations/{cid}/messages?q=planilha_alpha", headers=h_a).json()
    assert [m["id"] for m in by_filename["items"]] == [m_att["id"]]

    # Filtro somente anexos
    only_att = client.get(f"/chat/conversations/{cid}/messages?somente_anexos=true", headers=h_a).json()
    assert [m["id"] for m in only_att["items"]] == [m_att["id"]]

    # Confirmação de leitura (read receipt)
    read_res = client.post(f"/chat/conversations/{cid}/read", headers=h_b)
    assert read_res.status_code == 200
    assert read_res.json()["last_read_at"] is not None

    convs_a = client.get("/chat/conversations", headers=h_a).json()
    conv_a = next(c for c in convs_a if c["id"] == cid)
    part_b = next(p for p in conv_a["participants"] if p["id"] == u_b["id"])
    assert part_b["last_read_at"] is not None


def test_chat_v2_group_management_rename_add_remove_and_leave(client, auth):
    u_a, h_a = _create_and_login(client, auth, nome="Criador Grupo", departamento_chave="ti")
    u_b, h_b = _create_and_login(client, auth, nome="Membro B", departamento_chave="rh")
    u_c, h_c = _create_and_login(client, auth, nome="Membro C", departamento_chave="compras")

    grp = client.post(
        "/chat/groups",
        json={"name": "Squad Inicial", "participant_ids": [u_b["id"]]},
        headers=h_a,
    )
    assert grp.status_code == 201, grp.text
    gid = grp.json()["id"]
    assert grp.json()["created_by_user_id"] == u_a["id"]

    # Renomear grupo
    renamed = client.patch(
        f"/chat/groups/{gid}",
        json={"name": "Squad Operações"},
        headers=h_b,
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["display_name"] == "Squad Operações"

    # Adicionar membro C
    added = client.post(
        f"/chat/groups/{gid}/members",
        json={"participant_ids": [u_c["id"]]},
        headers=h_a,
    )
    assert added.status_code == 200, added.text
    assert {p["id"] for p in added.json()["participants"]} == {u_a["id"], u_b["id"], u_c["id"]}

    # Membro B (não-criador, não-admin) não pode remover C (403)
    assert client.delete(
        f"/chat/groups/{gid}/members/{u_c['id']}",
        headers=h_b,
    ).status_code == 403

    # Criador A remove C
    removed = client.delete(
        f"/chat/groups/{gid}/members/{u_c['id']}",
        headers=h_a,
    )
    assert removed.status_code == 200, removed.text
    assert removed.json()["remaining_members"] == 2
    assert client.get(f"/chat/conversations/{gid}/messages", headers=h_c).status_code == 404

    # Membro B sai do grupo, depois A sai -> grupo removido quando fica sem membros
    left_b = client.post(f"/chat/groups/{gid}/leave", headers=h_b)
    assert left_b.status_code == 200
    assert left_b.json()["remaining_members"] == 1

    left_a = client.post(f"/chat/groups/{gid}/leave", headers=h_a)
    assert left_a.status_code == 200
    assert left_a.json()["remaining_members"] == 0
    assert client.get(f"/chat/conversations/{gid}/messages", headers=h_a).status_code == 404


def test_chat_v2_websocket_typing_and_reply(client, auth):
    u_a, h_a = _create_and_login(client, auth, nome="WS Alice", departamento_chave="ti")
    u_b, h_b = _create_and_login(client, auth, nome="WS Bruno", departamento_chave="rh")

    cid = client.post(f"/chat/direct/{u_b['id']}", headers=h_a).json()["id"]
    first_msg = client.post(
        f"/chat/conversations/{cid}/messages",
        json={"content": "Olá via REST"},
        headers=h_a,
    ).json()

    ticket_a = client.post("/auth/ws-ticket", headers=h_a).json()["ticket"]
    ticket_b = client.post("/auth/ws-ticket", headers=h_b).json()["ticket"]

    with client.websocket_connect(f"/ws?ticket={ticket_a}") as ws_a:
        with client.websocket_connect(f"/ws?ticket={ticket_b}") as ws_b:
            # Drena presença inicial se houver
            ws_a.send_json({"type": "dm_typing", "conversation_id": cid, "is_typing": True})
            received_typing = None
            for _ in range(5):
                ev = ws_b.receive_json()
                if ev.get("tipo") == "dm_typing":
                    received_typing = ev
                    break
            assert received_typing is not None
            assert received_typing["user_id"] == u_a["id"]
            assert received_typing["is_typing"] is True

            ws_b.send_json({
                "type": "dm_send",
                "conversation_id": cid,
                "content": "Respondendo via WS!",
                "reply_to_message_id": first_msg["id"],
            })
            received_msg = None
            for _ in range(5):
                ev = ws_a.receive_json()
                if ev.get("tipo") == "dm_message":
                    received_msg = ev["message"]
                    break
            assert received_msg is not None
            assert received_msg["content"] == "Respondendo via WS!"
            assert received_msg["reply_to"]["id"] == first_msg["id"]


def test_alembic_migration_0020_upgrade_and_downgrade(tmp_path):
    db_file = tmp_path / "migration_0020.db"
    engine = create_engine(f"sqlite:///{db_file}")

    cfg = Config("alembic.ini")
    with engine.begin() as connection:
        cfg.attributes["connection"] = connection
        command.upgrade(cfg, "0020_chat_v2")
        insp = inspect(connection)
        assert "direct_message_reactions" in insp.get_table_names()
        dm_cols = {c["name"] for c in insp.get_columns("direct_messages")}
        assert {"reply_to_message_id", "edited_at", "deleted_at"} <= dm_cols

        command.downgrade(cfg, "0019_auto_assign_and_csat")
        insp = inspect(connection)
        assert "direct_message_reactions" not in insp.get_table_names()
        dm_cols_after = {c["name"] for c in insp.get_columns("direct_messages")}
        assert "reply_to_message_id" not in dm_cols_after
        assert "edited_at" not in dm_cols_after
        assert "deleted_at" not in dm_cols_after

        command.upgrade(cfg, "0020_chat_v2")
        assert "direct_message_reactions" in inspect(connection).get_table_names()

    engine.dispose()
