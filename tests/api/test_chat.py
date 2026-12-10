import base64
import uuid

import pytest


def _criar_usuario_e_logar(client, auth, *, nome, papel, departamento_chave=None):
    email = f"chat.{uuid.uuid4().hex[:8]}@lucia.com"
    senha = "chat-password-123"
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
    user = res.json()

    login = client.post("/auth/login", json={"email": email, "password": senha})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    return user, token, {"Authorization": f"Bearer {token}"}


def test_rbac_user_comum_bloqueado_e_oculto_no_chat(client, auth):
    comum, _, h_comum = _criar_usuario_e_logar(
        client, auth, nome="Usuario Comum Chat", papel="user", departamento_chave="ti"
    )
    op, _, h_op = _criar_usuario_e_logar(
        client, auth, nome="Operador Chat RBAC", papel="operator", departamento_chave="ti"
    )

    assert client.get("/chat/contacts", headers=h_comum).status_code == 403
    assert client.get("/chat/conversations", headers=h_comum).status_code == 403
    assert client.post(f"/chat/direct/{op['id']}", headers=h_comum).status_code == 403
    assert client.post(
        "/chat/groups",
        json={"name": "Grupo proibido", "participant_ids": [op["id"]]},
        headers=h_comum,
    ).status_code == 403

    # Operador consegue consultar contatos, e usuário comum não aparece na busca nem aceita DM
    contatos = client.get("/chat/contacts", headers=h_op)
    assert contatos.status_code == 200, contatos.text
    ids = {c["id"] for c in contatos.json()}
    assert comum["id"] not in ids
    assert op["id"] not in ids  # nunca lista o próprio usuário

    dm_comum = client.post(f"/chat/direct/{comum['id']}", headers=h_op)
    assert dm_comum.status_code == 404


def _ws_ticket(client, headers):
    res = client.post("/auth/ws-ticket", headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["ticket"]


def test_diretorio_contatos_busca_setor_e_presenca_websocket(client, auth):
    carlos, _, h_carlos = _criar_usuario_e_logar(
        client, auth, nome="Carlos FinChat", papel="operator", departamento_chave="financeiro"
    )
    maria, _, h_maria = _criar_usuario_e_logar(
        client, auth, nome="Maria RhChat", papel="operator", departamento_chave="rh"
    )

    # Sem WS conectado, Carlos aparece OFFLINE
    busca_setor = client.get("/chat/contacts", params={"q": "Financeiro"}, headers=h_maria)
    assert busca_setor.status_code == 200, busca_setor.text
    encontrado = next((c for c in busca_setor.json() if c["id"] == carlos["id"]), None)
    assert encontrado is not None
    assert encontrado["sector_key"] == "financeiro"
    assert encontrado["is_online"] is False
    assert encontrado["online_status"] == "OFFLINE"

    # Conectando Carlos ao WebSocket -> ONLINE
    ticket_carlos = _ws_ticket(client, h_carlos)
    with client.websocket_connect(f"/ws?ticket={ticket_carlos}"):
        busca_online = client.get("/chat/contacts", params={"q": "Carlos FinChat"}, headers=h_maria)
        assert busca_online.status_code == 200
        c_online = next(c for c in busca_online.json() if c["id"] == carlos["id"])
        assert c_online["is_online"] is True
        assert c_online["online_status"] == "ONLINE"

        # Alterando presença do perfil para "em_reuniao" -> OCUPADO
        upd = client.patch(
            "/auth/me",
            json={"status_presenca": "em_reuniao"},
            headers=h_carlos,
        )
        assert upd.status_code == 200, upd.text
        busca_ocupado = client.get("/chat/contacts", params={"q": "Carlos FinChat"}, headers=h_maria)
        c_busy = next(c for c in busca_ocupado.json() if c["id"] == carlos["id"])
        assert c_busy["is_online"] is True
        assert c_busy["online_status"] == "OCUPADO"

    # Após desconectar -> OFFLINE novamente
    busca_offline = client.get("/chat/contacts", params={"q": "Carlos FinChat"}, headers=h_maria)
    c_off = next(c for c in busca_offline.json() if c["id"] == carlos["id"])
    assert c_off["is_online"] is False
    assert c_off["online_status"] == "OFFLINE"


def test_dm_sem_duplicidade_e_grupo_rapido_sem_admin(client, auth):
    joaquim, _, h_joaquim = _criar_usuario_e_logar(
        client, auth, nome="Joaquim TIChat", papel="operator", departamento_chave="ti"
    )
    maria, _, h_maria = _criar_usuario_e_logar(
        client, auth, nome="Maria RHChat2", papel="operator", departamento_chave="rh"
    )
    paulo, _, _ = _criar_usuario_e_logar(
        client, auth, nome="Paulo FinChat2", papel="operator", departamento_chave="financeiro"
    )

    dm1 = client.post(f"/chat/direct/{maria['id']}", headers=h_joaquim)
    assert dm1.status_code == 200, dm1.text
    dm2 = client.post(f"/chat/direct/{joaquim['id']}", headers=h_maria)
    assert dm2.status_code == 200, dm2.text
    assert dm1.json()["id"] == dm2.json()["id"]
    assert dm1.json()["type"] == "DIRECT"

    # Operador comum cria grupo rápido entre 3 setores sem precisar de permissão admin
    grupo = client.post(
        "/chat/groups",
        json={
            "name": "Alinhamento Folha",
            "participant_ids": [maria["id"], paulo["id"]],
        },
        headers=h_joaquim,
    )
    assert grupo.status_code == 201, grupo.text
    gdata = grupo.json()
    assert gdata["type"] == "GROUP"
    assert gdata["display_name"] == "Alinhamento Folha"
    assert {p["id"] for p in gdata["participants"]} == {joaquim["id"], maria["id"], paulo["id"]}


def test_ws_dm_send_presenca_nao_lidas_e_paginacao_cursor(client, auth):
    alice, tok_alice, h_alice = _criar_usuario_e_logar(
        client, auth, nome="Alice ChatWS", papel="operator", departamento_chave="ti"
    )
    bruno, tok_bruno, h_bruno = _criar_usuario_e_logar(
        client, auth, nome="Bruno ChatWS", papel="operator", departamento_chave="financeiro"
    )
    intruso, tok_intruso, h_intruso = _criar_usuario_e_logar(
        client, auth, nome="Intruso ChatWS", papel="operator", departamento_chave="rh"
    )

    conv = client.post(f"/chat/direct/{bruno['id']}", headers=h_alice).json()
    conv_id = conv["id"]

    ticket_a = _ws_ticket(client, h_alice)
    ticket_b = _ws_ticket(client, h_bruno)
    ticket_c = _ws_ticket(client, h_intruso)

    with client.websocket_connect(f"/ws?ticket={ticket_a}") as ws_a:
        with client.websocket_connect(f"/ws?ticket={ticket_b}") as ws_b:
            # Alice recebe notificação de presença online de Bruno
            pres = ws_a.receive_json()
            assert pres["type"] == "chat_presence"
            assert pres["user_id"] == bruno["id"]
            assert pres["is_online"] is True

            # Alice envia 3 mensagens via WebSocket
            for i in range(1, 4):
                ws_a.send_json({
                    "type": "dm_send",
                    "conversation_id": conv_id,
                    "content": f"Mensagem WS {i}",
                })
                evt_a = ws_a.receive_json()
                evt_b = ws_b.receive_json()
                assert evt_a["type"] == "dm_message"
                assert evt_b["type"] == "dm_message"
                assert evt_a["message"]["content"] == f"Mensagem WS {i}"
                assert evt_b["message"]["id"] == evt_a["message"]["id"]

            # Intruso tentando enviar via WS recebe erro
            with client.websocket_connect(f"/ws?ticket={ticket_c}") as ws_c:
                # Drena presença do intruso nos outros sockets
                ws_a.receive_json()
                ws_b.receive_json()
                ws_c.send_json({
                    "type": "dm_send",
                    "conversation_id": conv_id,
                    "content": "Tentativa não autorizada",
                })
                err = ws_c.receive_json()
                assert err["tipo"] == "erro"

    # Bruno tem 3 não lidas
    convs_bruno = client.get("/chat/conversations", headers=h_bruno).json()
    conv_b = next(c for c in convs_bruno if c["id"] == conv_id)
    assert conv_b["unread_count"] == 3
    assert conv_b["last_message"]["content"] == "Mensagem WS 3"

    # Intruso não acessa histórico
    assert client.get(f"/chat/conversations/{conv_id}/messages", headers=h_intruso).status_code == 404

    # Paginação por cursor (limit=2 -> últimas 2, depois before -> primeira)
    page1 = client.get(
        f"/chat/conversations/{conv_id}/messages",
        params={"limit": 2},
        headers=h_bruno,
    )
    assert page1.status_code == 200, page1.text
    p1 = page1.json()
    assert [m["content"] for m in p1["items"]] == ["Mensagem WS 2", "Mensagem WS 3"]
    assert p1["has_more"] is True
    assert p1["next_before"] == p1["items"][0]["id"]

    page2 = client.get(
        f"/chat/conversations/{conv_id}/messages",
        params={"limit": 2, "before": p1["next_before"]},
        headers=h_bruno,
    )
    assert page2.status_code == 200
    p2 = page2.json()
    assert [m["content"] for m in p2["items"]] == ["Mensagem WS 1"]
    assert p2["has_more"] is False

    # Marcar como lida zera o unread_count
    mark = client.post(f"/chat/conversations/{conv_id}/read", headers=h_bruno)
    assert mark.status_code == 200
    convs_after = client.get("/chat/conversations", headers=h_bruno).json()
    conv_b_after = next(c for c in convs_after if c["id"] == conv_id)
    assert conv_b_after["unread_count"] == 0


def test_converter_mensagens_chat_em_protocolo(client, auth):
    op_ti, _, h_ti = _criar_usuario_e_logar(
        client, auth, nome="Lucas TI Convert", papel="operator", departamento_chave="ti"
    )
    op_fin, _, h_fin = _criar_usuario_e_logar(
        client, auth, nome="Sofia Fin Convert", papel="operator", departamento_chave="financeiro"
    )

    conv = client.post(f"/chat/direct/{op_fin['id']}", headers=h_ti).json()
    conv_id = conv["id"]

    m1 = client.post(
        f"/chat/conversations/{conv_id}/messages",
        json={"content": "Precisamos estornar a NF 9921 do fornecedor Beta."},
        headers=h_ti,
    ).json()
    m2 = client.post(
        f"/chat/conversations/{conv_id}/messages",
        json={"content": "Pode formalizar para o Financeiro?"},
        headers=h_fin,
    ).json()

    conv_res = client.post(
        f"/chat/conversations/{conv_id}/convert-protocol",
        json={
            "departamento_chave": "financeiro",
            "descricao": f"Contexto do chat:\n- {m1['content']}\n- {m2['content']}",
            "critico": True,
            "message_ids": [m1["id"], m2["id"]],
        },
        headers=h_ti,
    )
    assert conv_res.status_code == 201, conv_res.text
    proto = conv_res.json()
    assert proto["departamento_origem_chave"] == "ti"
    assert proto["departamento_chave"] == "financeiro"
    assert proto["critico"] is True
    assert "NF 9921" in proto["descricao"]

    # Mensagens ficam marcadas com o número do protocolo gerado
    msgs = client.get(f"/chat/conversations/{conv_id}/messages", headers=h_ti).json()["items"]
    assert all(m["converted_protocol_numero"] == proto["numero"] for m in msgs)

    # Histórico do protocolo registra origem_chat_conversation_id
    hist_res = client.get(f"/protocolos/{proto['numero']}/historico", headers=h_ti)
    assert hist_res.status_code == 200, hist_res.text
    hist = hist_res.json()
    created_evt = next(h for h in hist if h["event"] == "created")
    assert created_evt["details"]["origem_chat_conversation_id"] == conv_id


def test_chat_anexos_validacao_download_isolamento_e_emojis(client, auth):
    ana, _, h_ana = _criar_usuario_e_logar(
        client, auth, nome="Ana AnexoChat", papel="operator", departamento_chave="ti"
    )
    beto, _, h_beto = _criar_usuario_e_logar(
        client, auth, nome="Beto AnexoChat", papel="operator", departamento_chave="financeiro"
    )
    estranho, _, h_estranho = _criar_usuario_e_logar(
        client, auth, nome="Estranho AnexoChat", papel="operator", departamento_chave="rh"
    )

    conv = client.post(f"/chat/direct/{beto['id']}", headers=h_ana).json()
    conv_id = conv["id"]

    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF"
    txt_bytes = "Resumo da folha 🚀✅\nLinha 2".encode("utf-8")

    # 1. Envia mensagem apenas com anexos (sem texto) + PDF e TXT
    res = client.post(
        f"/chat/conversations/{conv_id}/messages",
        json={
            "content": "",
            "anexos": [
                {
                    "nome_arquivo": "comprovante_2026.pdf",
                    "content_type": "application/pdf",
                    "conteudo_base64": base64.b64encode(pdf_bytes).decode(),
                },
                {
                    "nome_arquivo": "notas.txt",
                    "content_type": "text/plain",
                    "conteudo_base64": base64.b64encode(txt_bytes).decode(),
                },
            ],
        },
        headers=h_ana,
    )
    assert res.status_code == 201, res.text
    msg = res.json()
    assert msg["content"] == ""
    assert len(msg["anexos"]) == 2
    pdf_att = next(a for a in msg["anexos"] if a["content_type"] == "application/pdf")
    txt_att = next(a for a in msg["anexos"] if a["content_type"] == "text/plain")

    # 2. Participante baixa PDF inline (preview) e TXT sempre como attachment (segurança)
    dl_pdf = client.get(
        f"/chat/conversations/{conv_id}/attachments/{pdf_att['id']}",
        headers=h_beto,
    )
    assert dl_pdf.status_code == 200
    assert dl_pdf.content == pdf_bytes
    assert dl_pdf.headers["x-content-type-options"] == "nosniff"
    assert dl_pdf.headers["content-disposition"].startswith("inline;")

    dl_txt = client.get(
        f"/chat/conversations/{conv_id}/attachments/{txt_att['id']}",
        headers=h_beto,
    )
    assert dl_txt.status_code == 200
    assert dl_txt.content == txt_bytes
    assert dl_txt.headers["content-disposition"].startswith("attachment;")

    # 3. Não participante não pode baixar anexo (anti-IDOR)
    assert client.get(
        f"/chat/conversations/{conv_id}/attachments/{pdf_att['id']}",
        headers=h_estranho,
    ).status_code == 404

    # 4. Rejeita HTML/SVG e magic bytes falsificados
    fake_pdf = client.post(
        f"/chat/conversations/{conv_id}/messages",
        json={
            "content": "arquivo falso",
            "anexos": [{
                "nome_arquivo": "evil.pdf",
                "content_type": "application/pdf",
                "conteudo_base64": base64.b64encode(b"<script>alert(1)</script>").decode(),
            }],
        },
        headers=h_ana,
    )
    assert fake_pdf.status_code == 400

    html_att = client.post(
        f"/chat/conversations/{conv_id}/messages",
        json={
            "content": "",
            "anexos": [{
                "nome_arquivo": "page.html",
                "content_type": "text/html",
                "conteudo_base64": base64.b64encode(b"<html></html>").decode(),
            }],
        },
        headers=h_ana,
    )
    assert html_att.status_code == 400

    # 5. Mensagem com emojis persiste e aparece no histórico e na lista de conversas
    emoji_msg = client.post(
        f"/chat/conversations/{conv_id}/messages",
        json={"content": "Perfeito! Obrigado 🙏🚀🎉"},
        headers=h_beto,
    )
    assert emoji_msg.status_code == 201, emoji_msg.text
    assert emoji_msg.json()["content"] == "Perfeito! Obrigado 🙏🚀🎉"

    hist_msgs = client.get(f"/chat/conversations/{conv_id}/messages", headers=h_ana).json()["items"]
    assert len(hist_msgs[0]["anexos"]) == 2
    assert hist_msgs[-1]["content"] == "Perfeito! Obrigado 🙏🚀🎉"
