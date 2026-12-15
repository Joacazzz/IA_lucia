import base64
import datetime as dt
import uuid
from zoneinfo import ZoneInfo

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select

from app.db import database
from app.db.models import Protocol
from app.services.sla_service import calculate_sla_due_at, count_business_seconds, extend_sla_due_at
from app.services.sla_worker import scan_deadlines_and_escalate

_TZ = ZoneInfo("America/Sao_Paulo")
_VALID_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
_VALID_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _utc(year, month, day, hour, minute=0) -> dt.datetime:
    """Converte horário local de America/Sao_Paulo para UTC naive."""
    local = dt.datetime(year, month, day, hour, minute, tzinfo=_TZ)
    return local.astimezone(dt.timezone.utc).replace(tzinfo=None)


def test_create_protocol_with_initial_attachments_and_download(client, auth):
    pdf_b64 = base64.b64encode(_VALID_PDF).decode("ascii")
    png_b64 = "data:image/png;base64," + base64.b64encode(_VALID_PNG).decode("ascii")

    res = client.post(
        "/protocolos",
        json={
            "departamento_origem_chave": "rh",
            "departamento_chave": "ti",
            "descricao": "Protocolo com anexos na abertura",
            "anexos": [
                {
                    "nome_arquivo": "termo.pdf",
                    "content_type": "application/pdf",
                    "conteudo_base64": pdf_b64,
                },
                {
                    "nome_arquivo": "evidencia.png",
                    "content_type": "image/png",
                    "conteudo_base64": png_b64,
                },
            ],
        },
        headers=auth,
    )
    assert res.status_code == 201, res.text
    numero = res.json()["numero"]

    hist = client.get(f"/protocolos/{numero}/historico", headers=auth)
    assert hist.status_code == 200, hist.text
    created_entry = next(item for item in hist.json() if item["event"] == "created")
    assert created_entry["details"]["anexos"] == 2
    assert len(created_entry["anexos"]) == 2
    names = {att["nome_arquivo"] for att in created_entry["anexos"]}
    assert names == {"termo.pdf", "evidencia.png"}

    pdf_att = next(att for att in created_entry["anexos"] if att["nome_arquivo"] == "termo.pdf")
    dl = client.get(f"/protocolos/{numero}/anexos/{pdf_att['id']}?download=true", headers=auth)
    assert dl.status_code == 200
    assert dl.content == _VALID_PDF

    # Anexo inválido (magic bytes falsos) rejeita a criação sem gravar protocolo.
    bad = client.post(
        "/protocolos",
        json={
            "departamento_origem_chave": "rh",
            "departamento_chave": "ti",
            "descricao": "Tentativa com arquivo falsificado",
            "anexos": [
                {
                    "nome_arquivo": "falso.pdf",
                    "content_type": "application/pdf",
                    "conteudo_base64": base64.b64encode(b"nao-eh-pdf").decode("ascii"),
                }
            ],
        },
        headers=auth,
    )
    assert bad.status_code == 400


def test_advanced_protocol_filters_priority_assignee_template_and_dates(client, auth):
    # Cria operador no setor TI para filtrar por responsável.
    op_email = f"op.filter.{uuid.uuid4().hex[:8]}@lucia.com"
    op_res = client.post(
        "/usuarios",
        json={
            "nome": "Operador Filtro TI",
            "email": op_email,
            "senha": "senha-operador-123",
            "papel": "operator",
            "departamento_chave": "ti",
        },
        headers=auth,
    )
    assert op_res.status_code == 201, op_res.text
    op_user = op_res.json()

    # Lista responsáveis sem departamento (admin vê todos ativos do tenant).
    resp_all = client.get("/protocolos/responsaveis-disponiveis", headers=auth)
    assert resp_all.status_code == 200
    assert any(item["id"] == op_user["id"] for item in resp_all.json())

    # Busca um modelo de TI para filtrar por modelo_id.
    modelos = client.get("/protocolos/modelos?departamento=ti", headers=auth).json()
    assert len(modelos) > 0
    modelo = modelos[0]
    dados_modelo = {}
    for campo in modelo.get("campos", []):
        if campo.get("required"):
            dados_modelo[campo["key"]] = (
                campo["options"][0] if campo.get("type") == "select" and campo.get("options") else "Valor teste"
            )

    tag = f"adv-{uuid.uuid4().hex[:6]}"
    p_alta = client.post(
        "/protocolos",
        json={
            "departamento_origem_chave": "rh",
            "departamento_chave": "ti",
            "descricao": f"Demanda alta {tag}",
            "prioridade": "alta",
            "modelo_id": modelo["id"],
            "dados_formulario": dados_modelo,
        },
        headers=auth,
    ).json()
    p_baixa = client.post(
        "/protocolos",
        json={
            "departamento_origem_chave": "rh",
            "departamento_chave": "ti",
            "descricao": f"Demanda baixa {tag}",
            "prioridade": "baixa",
        },
        headers=auth,
    ).json()

    # Atribui p_alta ao operador e mantém p_baixa sem atribuição.
    assert client.patch(
        f"/protocolos/{p_alta['numero']}",
        json={"responsavel_user_id": op_user["id"]},
        headers=auth,
    ).status_code == 200

    # Ajusta data de p_baixa para 10 dias atrás para testar filtro por período.
    with database.SessionLocal() as db:
        rec = db.scalar(select(Protocol).where(Protocol.numero == p_baixa["numero"]))
        rec.criado_em = rec.criado_em - dt.timedelta(days=10)
        db.commit()

    # Filtro por prioridade
    by_prio = client.get(f"/protocolos?q={tag}&prioridade=alta", headers=auth).json()
    assert [p["numero"] for p in by_prio] == [p_alta["numero"]]

    # Filtro por responsável específico
    by_resp = client.get(f"/protocolos?q={tag}&responsavel_id={op_user['id']}", headers=auth).json()
    assert [p["numero"] for p in by_resp] == [p_alta["numero"]]

    # Filtro por "sem atribuição" (responsavel_id=0)
    unassigned = client.get(f"/protocolos?q={tag}&responsavel_id=0", headers=auth).json()
    assert [p["numero"] for p in unassigned] == [p_baixa["numero"]]

    # Filtro por modelo_id
    by_model = client.get(f"/protocolos?q={tag}&modelo_id={modelo['id']}", headers=auth).json()
    assert [p["numero"] for p in by_model] == [p_alta["numero"]]

    # Filtro por período (hoje até hoje retorna só p_alta; 12 a 8 dias atrás retorna só p_baixa)
    hoje = dt.datetime.now(_TZ).date()
    by_today = client.get(
        f"/protocolos?q={tag}&criado_de={hoje.isoformat()}&criado_ate={hoje.isoformat()}",
        headers=auth,
    ).json()
    assert [p["numero"] for p in by_today] == [p_alta["numero"]]

    old_start = (hoje - dt.timedelta(days=12)).isoformat()
    old_end = (hoje - dt.timedelta(days=8)).isoformat()
    by_old = client.get(
        f"/protocolos?q={tag}&criado_de={old_start}&criado_ate={old_end}",
        headers=auth,
    ).json()
    assert [p["numero"] for p in by_old] == [p_baixa["numero"]]


def test_sla_pause_business_hours_math_skips_weekends_and_holidays():
    # Expediente Seg-Sex 08h-18h. Sexta 2026-07-03, Segunda 2026-07-06 (feriado), Terça 2026-07-07.
    holiday = dt.date(2026, 7, 6)
    horario = "Seg-Sex 08h-18h"

    # Protocolo aberto Sexta 14h com SLA 6h úteis:
    # Sexta 14h-18h (4h) + Terça 08h-10h (2h) -> vencimento inicial Terça 10h.
    start = _utc(2026, 7, 3, 14, 0)
    due = calculate_sla_due_at(start, 6, horario=horario, holidays=[holiday])
    assert due == _utc(2026, 7, 7, 10, 0)

    # Pausa de Sexta 16h até Terça 10h:
    # Tempo útil pausado = Sexta 16h-18h (2h) + Terça 08h-10h (2h) = 4h (14400s).
    paused_at = _utc(2026, 7, 3, 16, 0)
    resumed_at = _utc(2026, 7, 7, 10, 0)
    secs = count_business_seconds(paused_at, resumed_at, horario=horario, holidays=[holiday])
    assert secs == 4 * 3600

    # Novo prazo = Terça 10h + 4h úteis = Terça 14h.
    new_due, added = extend_sla_due_at(
        due,
        paused_at,
        resumed_at,
        horario=horario,
        holidays=[holiday],
    )
    assert added == 4 * 3600
    assert new_due == _utc(2026, 7, 7, 14, 0)


def test_sla_pause_and_resume_in_workflow_worker_and_dashboard(client, auth):
    deptos = {d["chave"]: d for d in client.get("/departamentos", headers=auth).json()}
    orig_ti = deptos["ti"]

    # Garante SLA configurado no setor TI (24h/7 para o tempo de pausa ser sempre útil no teste).
    assert client.patch(
        "/departamentos/ti",
        json={"sla_horas": 4, "horario": "Todos os dias 24h"},
        headers=auth,
    ).status_code == 200

    try:
        p = client.post(
            "/protocolos",
            json={
                "departamento_origem_chave": "rh",
                "departamento_chave": "ti",
                "descricao": f"Teste pausa SLA {uuid.uuid4().hex[:6]}",
            },
            headers=auth,
        ).json()
        numero = p["numero"]
        assert p["sla_due_at"] is not None
        assert p["sla_paused_at"] is None
        assert p["sla_paused_seconds"] == 0

        # Entra em AGUARDANDO_DADO -> pausa SLA
        t_pause = client.post(
            f"/protocolos/{numero}/transicoes",
            json={"para_estado": "AGUARDANDO_DADO", "motivo": "Aguardando nota fiscal"},
            headers=auth,
        )
        assert t_pause.status_code == 200, t_pause.text
        paused_proto = t_pause.json()["protocolo"]
        assert paused_proto["sla_paused_at"] is not None

        # Simula que ficou pausado 2h atrás e o sla_due_at original já teria vencido 1h atrás.
        with database.SessionLocal() as db:
            rec = db.scalar(select(Protocol).where(Protocol.numero == numero))
            now_utc = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
            original_due = now_utc - dt.timedelta(hours=1)
            rec.sla_due_at = original_due
            rec.sla_paused_at = now_utc - dt.timedelta(hours=2)
            db.commit()

            # Worker de SLA NÃO deve gerar warning nem escalonamento enquanto pausado.
            summary, _ = scan_deadlines_and_escalate(db, now=now_utc)
            rec = db.scalar(select(Protocol).where(Protocol.numero == numero))
            assert rec.sla_warning_sent_at is None
            assert rec.sla_breached_sent_at is None
            assert not any(
                ev.get("protocolo") == numero and ev.get("tipo") in {"sla_alerta", "sla_escalonado"}
                for ev in summary["eventos"]
            )

        # Listagem de atrasados NÃO inclui o protocolo com SLA pausado.
        late_list = client.get(f"/protocolos?atrasados=true&q={numero}", headers=auth).json()
        assert late_list == []

        # Retoma EM_EXECUCAO -> limpa sla_paused_at, acumula sla_paused_seconds e prorroga sla_due_at.
        t_resume = client.post(
            f"/protocolos/{numero}/transicoes",
            json={"para_estado": "EM_EXECUCAO", "motivo": "Nota recebida"},
            headers=auth,
        )
        assert t_resume.status_code == 200, t_resume.text
        resumed_proto = t_resume.json()["protocolo"]
        assert resumed_proto["sla_paused_at"] is None
        assert resumed_proto["sla_paused_seconds"] >= 7000  # ~2h úteis pausadas
        resumed_due = dt.datetime.fromisoformat(resumed_proto["sla_due_at"].replace("Z", "+00:00")).replace(tzinfo=None)
        assert resumed_due > original_due + dt.timedelta(minutes=110)

        # Entra em BLOQUEADO e retoma -> pausa e limpa sla_paused_at
        t_block = client.post(
            f"/protocolos/{numero}/transicoes",
            json={"para_estado": "BLOQUEADO", "motivo": "Aguardando aprovação externa"},
            headers=auth,
        )
        assert t_block.status_code == 200
        assert t_block.json()["protocolo"]["sla_paused_at"] is not None

        t_unblock = client.post(
            f"/protocolos/{numero}/transicoes",
            json={"para_estado": "EM_EXECUCAO"},
            headers=auth,
        )
        assert t_unblock.status_code == 200
        assert t_unblock.json()["protocolo"]["sla_paused_at"] is None
    finally:
        client.patch(
            "/departamentos/ti",
            json={"sla_horas": orig_ti["sla_horas"], "horario": orig_ti["horario"]},
            headers=auth,
        )


def test_alembic_migration_0018_upgrade_and_downgrade(tmp_path):
    db_file = tmp_path / "migration_0018.db"
    engine = create_engine(f"sqlite:///{db_file}")

    cfg = Config("alembic.ini")
    with engine.begin() as connection:
        cfg.attributes["connection"] = connection
        command.upgrade(cfg, "0018_sla_pause")
        cols = {c["name"] for c in inspect(connection).get_columns("protocolos")}
        assert "sla_paused_at" in cols
        assert "sla_paused_seconds" in cols

        command.downgrade(cfg, "0017_password_reset_tokens")
        cols_after = {c["name"] for c in inspect(connection).get_columns("protocolos")}
        assert "sla_paused_at" not in cols_after
        assert "sla_paused_seconds" not in cols_after

        command.upgrade(cfg, "0018_sla_pause")
        cols_final = {c["name"] for c in inspect(connection).get_columns("protocolos")}
        assert "sla_paused_at" in cols_final
        assert "sla_paused_seconds" in cols_final

    engine.dispose()
