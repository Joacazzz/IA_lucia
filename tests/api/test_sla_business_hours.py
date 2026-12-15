import datetime as dt
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from app.api.routers import protocolos as protocolos_router
from app.services.sla_service import calculate_sla_due_at, parse_business_schedule

_SP = ZoneInfo("America/Sao_Paulo")


def _sp_to_naive_utc(year: int, month: int, day: int, hour: int, minute: int = 0) -> dt.datetime:
    return (
        dt.datetime(year, month, day, hour, minute, tzinfo=_SP)
        .astimezone(dt.timezone.utc)
        .replace(tzinfo=None)
    )


def test_parse_business_schedule_formatos_comuns():
    sched = parse_business_schedule("Seg-Sex 08h-18h")
    assert sched.weekdays == frozenset({0, 1, 2, 3, 4})
    assert sched.intervals == ((dt.time(8, 0), dt.time(18, 0)),)

    almoco = parse_business_schedule("Seg-Sex 08h-12h / 13h30-17h30")
    assert almoco.weekdays == frozenset({0, 1, 2, 3, 4})
    assert almoco.intervals == (
        (dt.time(8, 0), dt.time(12, 0)),
        (dt.time(13, 30), dt.time(17, 30)),
    )

    sabado = parse_business_schedule("Seg a Sáb 07:30 às 16:30")
    assert sched.weekdays < sabado.weekdays
    assert 5 in sabado.weekdays and 6 not in sabado.weekdays
    assert sabado.intervals == ((dt.time(7, 30), dt.time(16, 30)),)

    fallback = parse_business_schedule(None)
    assert fallback.weekdays == frozenset({0, 1, 2, 3, 4})
    assert fallback.intervals == ((dt.time(8, 0), dt.time(18, 0)),)


def test_sla_sexta_tarde_pula_fim_de_semana_e_feriado_municipal():
    # Sexta-feira 2026-08-14 às 16:00 BRT, expediente Seg-Sex 08h-18h, SLA = 4h úteis
    sexta_16h = _sp_to_naive_utc(2026, 8, 14, 16, 0)

    # Sem feriado na segunda: 2h na sexta (16h-18h) + 2h na segunda (08h-10h) -> seg 10:00 BRT
    due_sem_feriado = calculate_sla_due_at(
        sexta_16h,
        4,
        horario="Seg-Sex 08h-18h",
        holidays=[],
        tz_name="America/Sao_Paulo",
    )
    assert due_sem_feriado == _sp_to_naive_utc(2026, 8, 17, 10, 0)

    # Com feriado municipal na segunda (2026-08-17): vence apenas terça 2026-08-18 às 10:00 BRT
    feriado_municipal = SimpleNamespace(
        data=dt.date(2026, 8, 17),
        recorrente=False,
        ativo=True,
    )
    due_com_feriado = calculate_sla_due_at(
        sexta_16h,
        4,
        horario="Seg-Sex 08h-18h",
        holidays=[feriado_municipal],
        tz_name="America/Sao_Paulo",
    )
    assert due_com_feriado == _sp_to_naive_utc(2026, 8, 18, 10, 0)


def test_sla_fora_de_expediente_feriado_recorrente_e_intervalo_almoco():
    # Aberto sábado 2026-08-15 às 14:00 BRT -> começa segunda 08:00 + 3h -> seg 11:00 BRT
    sabado_14h = _sp_to_naive_utc(2026, 8, 15, 14, 0)
    assert calculate_sla_due_at(
        sabado_14h,
        3,
        horario="Seg-Sex 08h-18h",
        holidays=[],
        tz_name="America/Sao_Paulo",
    ) == _sp_to_naive_utc(2026, 8, 17, 11, 0)

    # Feriado recorrente anual (cadastrado em 2020-08-17) pula 2026-08-17 também
    recorrente = SimpleNamespace(
        data=dt.date(2020, 8, 17),
        recorrente=True,
        ativo=True,
    )
    assert calculate_sla_due_at(
        sabado_14h,
        3,
        horario="Seg-Sex 08h-18h",
        holidays=[recorrente],
        tz_name="America/Sao_Paulo",
    ) == _sp_to_naive_utc(2026, 8, 18, 11, 0)

    # Expediente com pausa de almoço: aberto quarta 2026-08-12 11:00, SLA = 2h -> 14:00 BRT
    quarta_11h = _sp_to_naive_utc(2026, 8, 12, 11, 0)
    assert calculate_sla_due_at(
        quarta_11h,
        2,
        horario="Seg-Sex 08h-12h / 13h-17h",
        holidays=[],
        tz_name="America/Sao_Paulo",
    ) == _sp_to_naive_utc(2026, 8, 12, 14, 0)


def test_api_feriados_e_calculo_sla_util_na_criacao_de_protocolo(client, auth, monkeypatch):
    # Lista inicial já traz os feriados nacionais padrão do seed
    lista = client.get("/departamentos/feriados", headers=auth)
    assert lista.status_code == 200, lista.text
    nomes = {f["nome"] for f in lista.json()}
    assert "Natal" in nomes

    # Cadastra feriado municipal na segunda-feira 2026-08-24
    criado = client.post(
        "/departamentos/feriados",
        headers=auth,
        json={
            "data": "2026-08-24",
            "nome": "Aniversário do Município Teste",
            "tipo": "municipal",
            "recorrente": False,
        },
    )
    assert criado.status_code == 201, criado.text
    feriado_id = criado.json()["id"]

    # Duplicado retorna 409
    assert client.post(
        "/departamentos/feriados",
        headers=auth,
        json={
            "data": "2026-08-24",
            "nome": "Aniversário do Município Teste",
            "tipo": "municipal",
            "recorrente": False,
        },
    ).status_code == 409

    try:
        # Configura SLA de 4h úteis no setor suporte (expediente Seg-Sex 08h-18h)
        assert client.patch(
            "/departamentos/suporte",
            headers=auth,
            json={"sla_horas": 4},
        ).status_code == 200

        # Simula criação na sexta-feira 2026-08-21 às 16:00 BRT
        sexta_16h_utc = _sp_to_naive_utc(2026, 8, 21, 16, 0)
        monkeypatch.setattr(protocolos_router, "utcnow", lambda: sexta_16h_utc)

        proto_res = client.post(
            "/protocolos",
            headers=auth,
            json={
                "departamento_origem_chave": "ti",
                "departamento_chave": "suporte",
                "descricao": "Protocolo sexta à tarde com feriado municipal na segunda",
            },
        )
        assert proto_res.status_code == 201, proto_res.text
        due_iso = proto_res.json()["sla_due_at"]
        due_dt = dt.datetime.fromisoformat(due_iso).astimezone(_SP)
        # Deve vencer terça 2026-08-25 às 10:00 BRT (pulou sáb, dom e feriado municipal de seg)
        assert (due_dt.year, due_dt.month, due_dt.day, due_dt.hour, due_dt.minute) == (
            2026, 8, 25, 10, 0
        )
    finally:
        client.delete(f"/departamentos/feriados/{feriado_id}", headers=auth)
        client.patch("/departamentos/suporte", headers=auth, json={"sla_horas": None})
