import datetime as dt
import uuid

from sqlalchemy import select

from app.db import database
from app.db.documents import utcnow
from app.db.models import Protocol
from app.services.sla_worker import scan_deadlines_and_escalate


def _criar_e_logar(client, auth, *, nome, papel="operator", setor=None):
    email = f"nt.{uuid.uuid4().hex[:8]}@lucia.com"
    senha = "notif-password-123"
    r = client.post(
        "/usuarios",
        headers=auth,
        json={
            "nome": nome,
            "email": email,
            "senha": senha,
            "papel": papel,
            "departamento_chave": setor,
        },
    )
    assert r.status_code == 201, r.text
    tok = client.post("/auth/login", json={"email": email, "password": senha}).json()["access_token"]
    return r.json(), {"Authorization": f"Bearer {tok}"}


def test_central_notificacoes_persiste_setor_atribuicao_sla_e_mencao_offline(client, auth):
    # Operador de Compras (offline — sem WebSocket) deve acumular alertas persistidos
    op_compras, h_compras = _criar_e_logar(
        client, auth, nome="Carla Compras Notif", papel="operator", setor="compras"
    )

    # 1. Protocolo novo chega no setor Compras -> gera "chegou_setor"
    p = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": "ti",
            "departamento_chave": "compras",
            "descricao": "Compra de licenças urgentes",
        },
    )
    assert p.status_code == 201, p.text
    numero = p.json()["numero"]

    # 2. Admin atribui o protocolo à Carla -> gera "atribuido_voce"
    assign = client.patch(
        f"/protocolos/{numero}",
        headers=auth,
        json={"responsavel_user_id": op_compras["id"]},
    )
    assert assign.status_code == 200, assign.text

    # 3. Admin menciona Carla em comentário -> gera "nova_mencao" também na Central
    comment = client.post(
        f"/protocolos/{numero}/comentarios",
        headers=auth,
        json={
            "comentario": f"@{op_compras['nome']} priorizar cotação hoje.",
            "mencoes_user_ids": [op_compras["id"]],
        },
    )
    assert comment.status_code == 201, comment.text

    # 4. Worker de SLA detecta SLA próximo e depois estourado -> gera "sla_alerta" e "sla_escalonado"
    with database.SessionLocal() as db:
        proto_obj = db.scalar(select(Protocol).where(Protocol.numero == numero))
        proto_obj.sla_due_at = utcnow() + dt.timedelta(minutes=20)
        db.commit()
        scan_deadlines_and_escalate(db, webhook_url="")

        proto_obj = db.scalar(select(Protocol).where(Protocol.numero == numero))
        proto_obj.sla_due_at = utcnow() - dt.timedelta(minutes=10)
        db.commit()
        scan_deadlines_and_escalate(db, webhook_url="")

    # Quando Carla entra, encontra TODOS os 5 alertas na Central de Notificações
    todas = client.get("/notificacoes", headers=h_compras)
    assert todas.status_code == 200, todas.text
    body = todas.json()
    tipos = {item["tipo"] for item in body["items"] if item["protocolo_numero"] == numero}
    assert {"chegou_setor", "atribuido_voce", "nova_mencao", "sla_alerta", "sla_escalonado"} <= tipos
    assert body["unread_count"] >= 5

    # Filtro por categoria "sla"
    sla_only = client.get("/notificacoes", params={"tipo": "sla"}, headers=h_compras).json()
    assert all(i["tipo"] in {"sla_alerta", "sla_escalonado", "protocolo_parado"} for i in sla_only["items"])
    assert len(sla_only["items"]) >= 2

    # Marcar uma notificação como lida reduz unread_count
    first_id = body["items"][0]["id"]
    before_unread = body["unread_count"]
    marked = client.patch(f"/notificacoes/{first_id}/lida", headers=h_compras)
    assert marked.status_code == 200
    assert marked.json()["read_at"] is not None

    after_one = client.get("/notificacoes", params={"somente_nao_lidas": "true"}, headers=h_compras).json()
    assert after_one["unread_count"] == before_unread - 1

    # Marcar todas como lidas zera o contador
    all_read = client.post("/notificacoes/marcar-todas-lidas", headers=h_compras)
    assert all_read.status_code == 200
    assert all_read.json()["atualizadas"] == before_unread - 1
    final_check = client.get("/notificacoes", headers=h_compras).json()
    assert final_check["unread_count"] == 0


def test_modelos_protocolo_por_setor_campos_prioridade_e_sla(client, auth):
    # Seed já traz modelos prontos para TI, Compras e Obras
    modelos = client.get("/protocolos/modelos", headers=auth)
    assert modelos.status_code == 200, modelos.text
    deptos_com_modelo = {m["departamento_chave"] for m in modelos.json()}
    assert {"ti", "compras", "obras"} <= deptos_com_modelo

    # Busca modelo crítico de TI (prioridade=critica, sla_horas=2)
    ti_modelos = client.get("/protocolos/modelos", params={"departamento": "ti"}, headers=auth).json()
    incidente = next(m for m in ti_modelos if m["prioridade"] == "critica")
    assert incidente["sla_horas"] == 2

    # Falta de campos obrigatórios retorna 422
    faltando = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": "rh",
            "departamento_chave": "ti",
            "modelo_id": incidente["id"],
            "dados_formulario": {"sistema_afetado": "ERP"},
        },
    )
    assert faltando.status_code == 422

    # Envio válido sem descrição livre preenche descrição, prioridade crítica, critico=True e SLA=2h
    criado = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": "rh",
            "departamento_chave": "ti",
            "modelo_id": incidente["id"],
            "dados_formulario": {
                "sistema_afetado": "ERP Folha",
                "impacto": "Setor inteiro",
                "erro_detalhes": "Erro 503 ao fechar folha mensal",
            },
        },
    )
    assert criado.status_code == 201, criado.text
    proto = criado.json()
    assert proto["modelo_id"] == incidente["id"]
    assert proto["modelo_nome"] == incidente["nome"]
    assert proto["prioridade"] == "critica"
    assert proto["critico"] is True
    assert proto["sla_horas"] == 2
    assert proto["sla_due_at"] is not None
    assert proto["dados_formulario"]["sistema_afetado"] == "ERP Folha"
    assert "ERP Folha" in proto["descricao"]

    # CRUD de modelo customizado pelo admin
    novo = client.post(
        "/protocolos/modelos",
        headers=auth,
        json={
            "departamento_chave": "obras",
            "nome": f"Tapa-buraco Emergencial {uuid.uuid4().hex[:5]}",
            "descricao": "Atendimento emergencial de via pública.",
            "prioridade": "alta",
            "sla_horas": 6,
            "campos": [
                {"key": "rua", "label": "Logradouro", "type": "text", "required": True},
                {"key": "bairro", "label": "Bairro", "type": "text", "required": True},
            ],
        },
    )
    assert novo.status_code == 201, novo.text
    modelo_id = novo.json()["id"]

    upd = client.patch(
        f"/protocolos/modelos/{modelo_id}",
        headers=auth,
        json={"sla_horas": 4, "ativo": False},
    )
    assert upd.status_code == 200
    assert upd.json()["sla_horas"] == 4
    assert upd.json()["ativo"] is False

    rem = client.delete(f"/protocolos/modelos/{modelo_id}", headers=auth)
    assert rem.status_code == 200
