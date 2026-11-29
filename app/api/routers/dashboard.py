import datetime as dt
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends

from ...core.access import protocol_filter
from ...core.config import settings
from ...core.security import require_permission
from ...db.database import get_db
from ...schemas import DiaTotal, ResumoOut

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])
_TZ = ZoneInfo(settings.TIMEZONE)


@router.get("/resumo", response_model=ResumoOut)
def resumo(
    db=Depends(get_db),
    _user: dict = Depends(require_permission("dashboard.read")),
):
    """Retorna em uma requisição os totais necessários para o dashboard."""
    filtro_setor = protocol_filter(_user)
    status_resultado = db.protocolos.aggregate([
        {"$match": filtro_setor},
        {"$group": {"_id": "$status", "total": {"$sum": 1}}},
    ])
    depto_resultado = db.protocolos.aggregate([
        {"$match": filtro_setor},
        {"$group": {"_id": "$departamento_chave", "total": {"$sum": 1}}},
    ])
    por_status = {item["_id"]: item["total"] for item in status_resultado}
    por_depto = {item["_id"]: item["total"] for item in depto_resultado}

    hoje = dt.datetime.now(_TZ).date()
    dias = [hoje - dt.timedelta(days=i) for i in range(6, -1, -1)]
    inicio_utc = (
        dt.datetime.combine(dias[0], dt.time.min, tzinfo=_TZ).astimezone(dt.timezone.utc).replace(tzinfo=None)
    )
    contagem = dict.fromkeys(dias, 0)
    filtro_periodo = protocol_filter(_user, {"criado_em": {"$gte": inicio_utc}})
    for doc in db.protocolos.find(filtro_periodo, {"criado_em": 1, "_id": 0}):
        criado = doc["criado_em"]
        local = criado.replace(tzinfo=dt.timezone.utc).astimezone(_TZ).date()
        if local in contagem:
            contagem[local] += 1

    recentes = list(
        db.protocolos.find(filtro_setor).sort([("criado_em", -1), ("id", -1)]).limit(5)
    )

    agora_utc = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    filtro_atrasados = protocol_filter(
        _user,
        {
            "status": {"$nin": ["Resolvido", "Cancelado"]},
            "sla_due_at": {"$lte": agora_utc},
        },
    )
    atrasados_por_depto = {}
    for protocolo in db.protocolos.find(
        filtro_atrasados,
        {"departamento_chave": 1, "_id": 0},
    ):
        chave = protocolo["departamento_chave"]
        atrasados_por_depto[chave] = atrasados_por_depto.get(chave, 0) + 1

    resolvidos = db.protocolos.find(
        protocol_filter(
            _user,
            {"status": "Resolvido", "resolvido_em": {"$exists": True}},
        ),
        {"departamento_chave": 1, "criado_em": 1, "resolvido_em": 1, "_id": 0},
    )
    tempos_por_depto = {}
    for protocolo in resolvidos:
        criado = protocolo["criado_em"]
        resolvido = protocolo["resolvido_em"]
        if criado.tzinfo is not None:
            criado = criado.astimezone(dt.timezone.utc).replace(tzinfo=None)
        if resolvido.tzinfo is not None:
            resolvido = resolvido.astimezone(dt.timezone.utc).replace(tzinfo=None)
        horas = max(0, (resolvido - criado).total_seconds() / 3600)
        tempos_por_depto.setdefault(protocolo["departamento_chave"], []).append(horas)

    medias_por_depto = {
        chave: round(sum(tempos) / len(tempos), 2)
        for chave, tempos in tempos_por_depto.items()
    }
    todos_tempos = [tempo for tempos in tempos_por_depto.values() for tempo in tempos]

    return ResumoOut(
        total=sum(por_status.values()),
        por_status=por_status,
        por_departamento=por_depto,
        ultimos_7_dias=[DiaTotal(data=d.isoformat(), total=n) for d, n in contagem.items()],
        recentes=recentes,
        atrasados=sum(atrasados_por_depto.values()),
        atrasados_por_departamento=atrasados_por_depto,
        tempo_medio_resolucao_horas=(
            round(sum(todos_tempos) / len(todos_tempos), 2)
            if todos_tempos
            else None
        ),
        tempo_medio_por_departamento_horas=medias_por_depto,
    )
