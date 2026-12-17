import datetime as dt
import hashlib
import hmac
import io
import json
import urllib.error

from app.core.config import settings
from app.core.time import utcnow
from app.db import database
from app.db.models import Protocol
from app.services import webhooks as webhooks_service
from app.services.sla_worker import scan_deadlines_and_escalate


class _FakeResponse:
    def __init__(self, status: int = 200):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_dispatch_webhook_assina_hmac_envia_headers_e_faz_retry_em_erro_transitorio(monkeypatch):
    url = "http://10.10.20.30:8080/hooks/lucia"
    secret = "segredo-hermes-hmac-123"
    monkeypatch.setattr(settings, "ALERT_WEBHOOK_URL", url)
    monkeypatch.setattr(settings, "ALERT_WEBHOOK_SECRET", secret)

    chamadas = []
    sleeps = []

    def fake_open(req, timeout=5):
        chamadas.append((req, timeout))
        if len(chamadas) == 1:
            raise urllib.error.HTTPError(
                url, 503, "Service Unavailable", hdrs=None, fp=io.BytesIO(b"busy")
            )
        if len(chamadas) == 2:
            raise TimeoutError("timed out")
        return _FakeResponse(200)

    monkeypatch.setattr(webhooks_service._webhook_opener, "open", fake_open)

    payload = {"tipo": "novo_protocolo_critico", "protocolo": "20261215-0001"}
    ok = webhooks_service.dispatch_webhook(
        url,
        payload,
        secret,
        max_retries=3,
        backoff_seconds=0.5,
        timeout_seconds=4,
        sleep_fn=sleeps.append,
    )

    assert ok is True
    assert len(chamadas) == 3
    assert sleeps == [0.5, 1.0]

    req, timeout = chamadas[-1]
    assert timeout == 4
    assert req.get_header("X-lucia-event") == "novo_protocolo_critico"
    assert req.get_header("X-lucia-delivery")
    expected_sig = "sha256=" + hmac.new(
        secret.encode("utf-8"), req.data, hashlib.sha256
    ).hexdigest()
    assert req.get_header("X-lucia-signature") == expected_sig
    assert json.loads(req.data.decode("utf-8")) == payload


def test_dispatch_webhook_nao_repete_em_erro_400(monkeypatch):
    url = "http://10.10.20.30:8080/hooks/lucia"
    monkeypatch.setattr(settings, "ALERT_WEBHOOK_URL", url)

    tentativas = 0

    def fake_open(req, timeout=5):
        nonlocal tentativas
        tentativas += 1
        raise urllib.error.HTTPError(
            url, 400, "Bad Request", hdrs=None, fp=io.BytesIO(b"bad")
        )

    monkeypatch.setattr(webhooks_service._webhook_opener, "open", fake_open)

    ok = webhooks_service.dispatch_webhook(
        url,
        {"tipo": "sla_escalonado"},
        "",
        max_retries=3,
        backoff_seconds=0.1,
        sleep_fn=lambda _: None,
    )
    assert ok is False
    assert tentativas == 1


def test_webhook_dispara_em_protocolo_critico_e_promocao_mas_nao_em_normal(
    client, auth, monkeypatch
):
    recebidos = []

    def fake_dispatch(payload):
        recebidos.append(payload)
        return True

    monkeypatch.setattr(
        "app.api.routers.protocolos.dispatch_configured_webhook",
        fake_dispatch,
    )

    # 1. Protocolo normal NÃO dispara webhook emergencial
    r_normal = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": "suporte",
            "departamento_chave": "ti",
            "descricao": "Solicitação comum sem urgência",
            "prioridade": "normal",
            "critico": False,
        },
    )
    assert r_normal.status_code == 201, r_normal.text
    assert recebidos == []
    num_normal = r_normal.json()["numero"]

    # 2. Promover protocolo normal para crítico via PATCH dispara webhook
    r_promo = client.patch(
        f"/protocolos/{num_normal}",
        headers=auth,
        json={"prioridade": "critica"},
    )
    assert r_promo.status_code == 200, r_promo.text
    assert r_promo.json()["critico"] is True
    assert len(recebidos) == 1
    assert recebidos[0]["tipo"] == "protocolo_promovido_critico"
    assert recebidos[0]["severidade"] == "critical"
    assert recebidos[0]["protocolo"] == num_normal
    assert recebidos[0]["critico"] is True

    # 3. Novo protocolo crítico já dispara webhook imediatamente na criação
    r_crit = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": "suporte",
            "departamento_chave": "ti",
            "descricao": "File server fora do ar para toda a empresa",
            "prioridade": "critica",
        },
    )
    assert r_crit.status_code == 201, r_crit.text
    assert len(recebidos) == 2
    assert recebidos[1]["tipo"] == "novo_protocolo_critico"
    assert recebidos[1]["severidade"] == "critical"
    assert recebidos[1]["protocolo"] == r_crit.json()["numero"]
    assert recebidos[1]["departamento"] == "ti"
    assert "File server fora do ar" in recebidos[1]["descricao"]


def test_sla_worker_enriquece_payload_para_hermes(client, auth):
    r = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": "suporte",
            "departamento_chave": "ti",
            "descricao": "Link principal pfSense oscilando",
            "prioridade": "alta",
            "critico": True,
        },
    )
    assert r.status_code == 201, r.text
    p = r.json()
    agora = utcnow()
    with database.SessionLocal.begin() as db:
        obj = db.get(Protocol, p["id"])
        obj.sla_due_at = agora - dt.timedelta(minutes=20)
        obj.atualizado_em = agora - dt.timedelta(hours=30)

    capturados = []

    def fake_sender(url, payload, secret):
        capturados.append(payload)
        return True

    with database.SessionLocal() as db:
        scan_deadlines_and_escalate(
            db,
            now=agora,
            warning_minutes=60,
            stalled_hours=24,
            webhook_url="http://10.10.20.30:8080/hooks/lucia",
            webhook_secret="segredo",
            webhook_sender=fake_sender,
        )

    eventos_deste = [ev for ev in capturados if ev.get("protocolo") == p["numero"]]
    tipos = {ev["tipo"] for ev in eventos_deste}
    assert {"sla_escalonado", "protocolo_parado"} <= tipos
    for ev in eventos_deste:
        assert ev["critico"] is True
        assert ev["prioridade"] == "alta"
        assert "pfSense oscilando" in ev["descricao"]


def test_hermes_api_key_escopo_restrito_ler_abrir_comentar_e_bloqueios(
    client, auth, monkeypatch
):
    hermes_key = "hermes-secret-key-proxmox-lan-2026"
    monkeypatch.setattr(settings, "HERMES_API_KEY", hermes_key)
    monkeypatch.setattr(settings, "HERMES_ACTOR_NAME", "Agente Hermes")
    monkeypatch.setattr(settings, "HERMES_WEBHOOK_ECHO_SELF", False)

    webhooks_eco = []
    monkeypatch.setattr(
        "app.api.routers.protocolos.dispatch_configured_webhook",
        lambda payload: webhooks_eco.append(payload) or True,
    )

    # Chave errada -> 401
    assert client.get("/protocolos", headers={"X-API-Key": "chave-errada"}).status_code == 401

    hermes_x = {"X-API-Key": hermes_key}
    hermes_bearer = {"Authorization": f"Bearer {hermes_key}"}

    # 1. Humano cria protocolo em outro setor -> Hermes consegue LER todos (leitura global)
    r_humano = client.post(
        "/protocolos",
        headers=auth,
        json={
            "departamento_origem_chave": "rh",
            "departamento_chave": "financeiro",
            "descricao": "Queda do ERP financeiro",
            "prioridade": "critica",
        },
    )
    assert r_humano.status_code == 201, r_humano.text
    num_humano = r_humano.json()["numero"]
    assert len(webhooks_eco) == 1  # humano gerou alerta

    r_list = client.get("/protocolos", params={"critico": "true"}, headers=hermes_x)
    assert r_list.status_code == 200, r_list.text
    assert num_humano in {item["numero"] for item in r_list.json()}

    r_get = client.get(f"/protocolos/{num_humano}", headers=hermes_bearer)
    assert r_get.status_code == 200, r_get.text
    assert r_get.json()["numero"] == num_humano

    assert client.get("/departamentos", headers=hermes_x).status_code == 200
    assert client.get("/dashboard/resumo", headers=hermes_x).status_code == 200

    # 2. Hermes consegue COMENTAR diagnóstico no protocolo existente
    r_comment = client.post(
        f"/protocolos/{num_humano}/comentarios",
        headers=hermes_x,
        json={
            "comentario": "[Diagnóstico Hermes] Zabbix sem alertas; AD e pfSense ok."
        },
    )
    assert r_comment.status_code == 201, r_comment.text
    comment_data = r_comment.json()
    assert comment_data["actor_nome"] == "Agente Hermes"
    assert comment_data["actor_role"] == "service_agent"
    assert comment_data["trigger_type"] == "ia"
    assert comment_data["trigger_source"] == "service:hermes"

    r_hist = client.get(f"/protocolos/{num_humano}/historico", headers=hermes_x)
    assert r_hist.status_code == 200, r_hist.text
    assert any("Zabbix sem alertas" in (h.get("comentario") or "") for h in r_hist.json())

    # 3. Hermes consegue ABRIR protocolo crítico (sem eco de webhook e sem violar FK)
    r_open = client.post(
        "/protocolos",
        headers=hermes_x,
        json={
            "departamento_origem_chave": "suporte",
            "departamento_chave": "ti",
            "prioridade": "critica",
            "descricao": "[Zabbix] Host srv-ad01 com perda de pacotes acima de 40%",
        },
    )
    assert r_open.status_code == 201, r_open.text
    p_hermes = r_open.json()
    assert p_hermes["criado_por_user_id"] is None
    assert p_hermes["criado_por_nome"] == "Agente Hermes"
    assert p_hermes["critico"] is True
    # Não disparou webhook de eco porque foi aberto pelo próprio Hermes
    assert len(webhooks_eco) == 1

    # 4. Tudo fora de (ler / abrir / comentar) deve ser BLOQUEADO com 403
    assert (
        client.patch(
            f"/protocolos/{num_humano}",
            headers=hermes_x,
            json={"status": "Em andamento"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/protocolos/{num_humano}/transicoes",
            headers=hermes_x,
            json={"para_estado": "EM_EXECUCAO"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/protocolos/{num_humano}/intencao",
            headers=hermes_x,
            json={"intencao": "iniciar_execucao"},
        ).status_code
        == 403
    )
    assert (
        client.post(f"/protocolos/{num_humano}/arquivar", headers=hermes_x).status_code
        == 403
    )
    assert (
        client.post(
            f"/protocolos/{num_humano}/avaliacao",
            headers=hermes_x,
            json={"nota": 5},
        ).status_code
        == 403
    )
    assert client.get("/usuarios", headers=hermes_x).status_code == 403
    assert client.get("/roles", headers=hermes_x).status_code == 403
    assert client.get("/aprovacoes", headers=hermes_x).status_code == 403
    assert client.get("/chat/conversations", headers=hermes_x).status_code == 403
    assert client.get("/notificacoes", headers=hermes_x).status_code == 403
    assert client.post("/auth/ws-ticket", headers=hermes_x, json={}).status_code == 403
    assert client.get("/auth/me", headers=hermes_x).status_code == 403

    # 5. Quando HERMES_API_KEY estiver vazia, a chave deixa de funcionar
    monkeypatch.setattr(settings, "HERMES_API_KEY", "")
    assert client.get("/protocolos", headers=hermes_x).status_code == 401
