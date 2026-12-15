import datetime as dt
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import Date, cast, func, select

from ...core.config import settings
from ...core.security import require_any_permission
from ...db.database import get_db
from ...db.models import Protocol
from ...schemas import DiaTotal, ResumoOut
from ...services.access_service import protocol_filter

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])
_TZ = ZoneInfo(settings.TIMEZONE)


@router.get("/resumo", response_model=ResumoOut)
def resumo(
    db=Depends(get_db),
    _user: dict = Depends(require_any_permission("dashboard.read", "metrics:read")),
):
    """Retorna em uma requisição os totais necessários para o dashboard."""
    conditions = protocol_filter(_user)
    status_resultado = db.execute(
        select(Protocol.status, func.count())
        .where(*conditions)
        .group_by(Protocol.status)
    )
    depto_resultado = db.execute(
        select(Protocol.departamento_chave, func.count())
        .where(*conditions)
        .group_by(Protocol.departamento_chave)
    )
    por_status = {status: total for status, total in status_resultado}
    por_depto = {department: total for department, total in depto_resultado}

    hoje = dt.datetime.now(_TZ).date()
    dias = [hoje - dt.timedelta(days=i) for i in range(6, -1, -1)]
    inicio_utc = (
        dt.datetime.combine(dias[0], dt.time.min, tzinfo=_TZ).astimezone(dt.timezone.utc).replace(tzinfo=None)
    )
    fim_utc = (
        dt.datetime.combine(hoje + dt.timedelta(days=1), dt.time.min, tzinfo=_TZ)
        .astimezone(dt.timezone.utc)
        .replace(tzinfo=None)
    )
    contagem = dict.fromkeys(dias, 0)
    if db.bind.dialect.name == "postgresql":
        data_local = cast(
            func.timezone(_TZ.key, func.timezone("UTC", Protocol.criado_em)),
            Date,
        )
        totais_por_dia = db.execute(
            select(data_local, func.count())
            .where(
                *conditions,
                Protocol.criado_em >= inicio_utc,
                Protocol.criado_em < fim_utc,
            )
            .group_by(data_local)
        )
        for data, total in totais_por_dia:
            if data in contagem:
                contagem[data] = total
    else:
        datas = db.scalars(
            select(Protocol.criado_em).where(
                *conditions, Protocol.criado_em >= inicio_utc, Protocol.criado_em < fim_utc
            )
        )
        for criado in datas:
            local = criado.replace(tzinfo=dt.timezone.utc).astimezone(_TZ).date()
            if local in contagem:
                contagem[local] += 1

    recentes = list(db.scalars(
        select(Protocol)
        .where(*conditions)
        .order_by(Protocol.criado_em.desc(), Protocol.id.desc())
        .limit(5)
    ))

    agora_utc = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    atrasados_resultado = db.execute(
        select(Protocol.departamento_chave, func.count())
        .where(
            *conditions,
            Protocol.status.not_in(["Resolvido", "Cancelado"]),
            Protocol.sla_paused_at.is_(None),
            Protocol.sla_due_at <= agora_utc,
        )
        .group_by(Protocol.departamento_chave)
    )
    atrasados_por_depto = {
        department: total for department, total in atrasados_resultado
    }

    resolvidos = db.execute(
        select(
            Protocol.departamento_chave,
            Protocol.criado_em,
            Protocol.resolvido_em,
        ).where(
            *conditions,
            Protocol.status == "Resolvido",
            Protocol.resolvido_em.is_not(None),
        )
    )
    tempos_por_depto = {}
    for department, criado, resolvido in resolvidos:
        if criado.tzinfo is not None:
            criado = criado.astimezone(dt.timezone.utc).replace(tzinfo=None)
        if resolvido.tzinfo is not None:
            resolvido = resolvido.astimezone(dt.timezone.utc).replace(tzinfo=None)
        horas = max(0, (resolvido - criado).total_seconds() / 3600)
        tempos_por_depto.setdefault(department, []).append(horas)

    medias_por_depto = {
        chave: round(sum(tempos) / len(tempos), 2)
        for chave, tempos in tempos_por_depto.items()
    }
    todos_tempos = [tempo for tempos in tempos_por_depto.values() for tempo in tempos]

    avaliacoes = db.execute(
        select(
            Protocol.departamento_chave,
            Protocol.csat_nota,
        ).where(
            *conditions,
            Protocol.csat_nota.is_not(None),
        )
    )
    csat_notas_por_depto: dict[str, list[int]] = {}
    todas_notas: list[int] = []
    for department, nota in avaliacoes:
        if nota is None:
            continue
        csat_notas_por_depto.setdefault(department, []).append(int(nota))
        todas_notas.append(int(nota))

    csat_total = len(todas_notas)
    csat_media = round(sum(todas_notas) / csat_total, 2) if csat_total else None
    csat_satisfeitos = sum(1 for nota in todas_notas if nota >= 4)
    csat_taxa = round((csat_satisfeitos / csat_total) * 100, 1) if csat_total else None
    csat_por_depto = {
        chave: round(sum(notas) / len(notas), 2)
        for chave, notas in csat_notas_por_depto.items()
    }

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
        csat_media=csat_media,
        csat_total_avaliacoes=csat_total,
        csat_taxa_satisfacao=csat_taxa,
        csat_por_departamento=csat_por_depto,
    )
