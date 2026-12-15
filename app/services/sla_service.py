"""Cálculo de SLA em horas úteis respeitando expediente do departamento e feriados."""
from __future__ import annotations

import datetime as dt
import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable, Protocol as TypingProtocol
from zoneinfo import ZoneInfo

from sqlalchemy import select

from ..core.config import settings

_DEFAULT_WEEKDAYS = frozenset({0, 1, 2, 3, 4})  # Segunda a Sexta
_DEFAULT_INTERVALS: tuple[tuple[dt.time, dt.time], ...] = (
    (dt.time(8, 0), dt.time(18, 0)),
)
_MAX_CALENDAR_SCAN_DAYS = 3650  # teto de segurança (10 anos)

_DAY_TOKENS = {
    "seg": 0,
    "segunda": 0,
    "ter": 1,
    "terca": 1,
    "qua": 2,
    "quarta": 2,
    "qui": 3,
    "quinta": 3,
    "sex": 4,
    "sexta": 4,
    "sab": 5,
    "sabado": 5,
    "dom": 6,
    "domingo": 6,
}

_DAY_RANGE_RE = re.compile(
    r"\b(seg(?:unda)?|ter(?:ca)?|qua(?:rta)?|qui(?:nta)?|sex(?:ta)?|sab(?:ado)?|dom(?:ingo)?)"
    r"\s*(?:-|a|ate)\s*"
    r"(seg(?:unda)?|ter(?:ca)?|qua(?:rta)?|qui(?:nta)?|sex(?:ta)?|sab(?:ado)?|dom(?:ingo)?)\b"
)
_DAY_SINGLE_RE = re.compile(
    r"\b(seg(?:unda)?|ter(?:ca)?|qua(?:rta)?|qui(?:nta)?|sex(?:ta)?|sab(?:ado)?|dom(?:ingo)?)\b"
)
_TIME_INTERVAL_RE = re.compile(
    r"\b(\d{1,2})(?:(?::|h)(\d{2})|h)\s*(?:-|a|as|ate)\s*(\d{1,2})(?:(?::|h)(\d{2})|h)\b"
)


class HolidayLike(TypingProtocol):
    data: dt.date
    recorrente: bool
    ativo: bool


@dataclass(frozen=True)
class BusinessSchedule:
    weekdays: frozenset[int]
    intervals: tuple[tuple[dt.time, dt.time], ...]


def _normalize(text: str) -> str:
    folded = unicodedata.normalize("NFD", text.lower())
    return "".join(ch for ch in folded if unicodedata.category(ch) != "Mn")


def _parse_time(hour_str: str, minute_str: str | None) -> dt.time | None:
    hour = int(hour_str)
    minute = int(minute_str) if minute_str else 0
    if hour == 24 and minute == 0:
        return dt.time(23, 59, 59)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return dt.time(hour, minute)


def parse_business_schedule(horario: str | None) -> BusinessSchedule:
    """Interpreta strings de expediente como 'Seg-Sex 08h-18h' ou 'Seg-Sex 08h-12h / 13h-17h'.

    Se o texto estiver vazio ou não puder ser interpretado, usa o expediente padrão
    (Segunda a Sexta, 08:00–18:00).
    """
    if not horario or not horario.strip():
        return BusinessSchedule(_DEFAULT_WEEKDAYS, _DEFAULT_INTERVALS)

    norm = _normalize(horario)

    # 1. Dias da semana
    weekdays: set[int] = set()
    if "todos os dias" in norm or "24h" in norm or "24/7" in norm:
        weekdays = {0, 1, 2, 3, 4, 5, 6}
    else:
        for start_tok, end_tok in _DAY_RANGE_RE.findall(norm):
            start_day = _DAY_TOKENS[start_tok]
            end_day = _DAY_TOKENS[end_tok]
            if start_day <= end_day:
                weekdays.update(range(start_day, end_day + 1))
            else:
                weekdays.update(range(start_day, 7))
                weekdays.update(range(0, end_day + 1))
        if not weekdays:
            for tok in _DAY_SINGLE_RE.findall(norm):
                weekdays.add(_DAY_TOKENS[tok])
    if not weekdays:
        weekdays = set(_DEFAULT_WEEKDAYS)

    # 2. Intervalos de horário (suporta turno único ou manhã/tarde com pausa de almoço)
    intervals: list[tuple[dt.time, dt.time]] = []
    if "24h" in norm or "24/7" in norm:
        intervals = [(dt.time(0, 0), dt.time(23, 59, 59))]
    else:
        for h1, m1, h2, m2 in _TIME_INTERVAL_RE.findall(norm):
            t1 = _parse_time(h1, m1)
            t2 = _parse_time(h2, m2)
            if t1 is not None and t2 is not None and t2 > t1:
                intervals.append((t1, t2))
        if intervals:
            intervals.sort(key=lambda pair: pair[0])
            # Funde intervalos sobrepostos
            merged: list[tuple[dt.time, dt.time]] = [intervals[0]]
            for start_t, end_t in intervals[1:]:
                prev_start, prev_end = merged[-1]
                if start_t <= prev_end:
                    merged[-1] = (prev_start, max(prev_end, end_t))
                else:
                    merged.append((start_t, end_t))
            intervals = merged

    if not intervals:
        intervals = list(_DEFAULT_INTERVALS)

    return BusinessSchedule(frozenset(weekdays), tuple(intervals))


def _to_aware_utc(value: dt.datetime) -> dt.datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=dt.timezone.utc)
    return value.astimezone(dt.timezone.utc)


def _build_holiday_sets(
    holidays: Iterable[HolidayLike | dt.date],
) -> tuple[set[dt.date], set[tuple[int, int]]]:
    fixed_holidays: set[dt.date] = set()
    recurring_holidays: set[tuple[int, int]] = set()
    for item in holidays:
        if isinstance(item, dt.date) and not isinstance(item, dt.datetime):
            fixed_holidays.add(item)
        else:
            if not getattr(item, "ativo", True):
                continue
            item_date: dt.date = item.data
            if getattr(item, "recorrente", False):
                recurring_holidays.add((item_date.month, item_date.day))
            else:
                fixed_holidays.add(item_date)
    return fixed_holidays, recurring_holidays


def add_business_duration(
    start_utc: dt.datetime,
    duration: dt.timedelta,
    *,
    horario: str | None = None,
    holidays: Iterable[HolidayLike | dt.date] = (),
    tz_name: str | None = None,
) -> dt.datetime:
    """Soma uma duração útil (``timedelta``) a ``start_utc`` respeitando expediente e feriados."""
    start_aware = _to_aware_utc(start_utc)
    if duration <= dt.timedelta(0):
        return start_aware.replace(tzinfo=None)

    tz = ZoneInfo(tz_name or settings.TIMEZONE)
    cursor = start_aware.astimezone(tz)
    schedule = parse_business_schedule(horario)
    fixed_holidays, recurring_holidays = _build_holiday_sets(holidays)
    remaining = duration

    for _ in range(_MAX_CALENDAR_SCAN_DAYS):
        day = cursor.date()
        is_holiday = day in fixed_holidays or (day.month, day.day) in recurring_holidays
        if day.weekday() in schedule.weekdays and not is_holiday:
            for iv_start_t, iv_end_t in schedule.intervals:
                iv_start = dt.datetime.combine(day, iv_start_t, tzinfo=tz)
                iv_end = dt.datetime.combine(day, iv_end_t, tzinfo=tz)
                if cursor >= iv_end:
                    continue
                effective_start = cursor if cursor > iv_start else iv_start
                available = iv_end - effective_start
                if available <= dt.timedelta(0):
                    continue
                if remaining <= available:
                    due_local = effective_start + remaining
                    return due_local.astimezone(dt.timezone.utc).replace(tzinfo=None)
                remaining -= available
                cursor = iv_end

        next_day = day + dt.timedelta(days=1)
        cursor = dt.datetime.combine(next_day, dt.time(0, 0), tzinfo=tz)

    # Fallback de segurança caso a agenda seja totalmente bloqueada por feriados
    return (start_aware + duration).replace(tzinfo=None)


def count_business_seconds(
    start_utc: dt.datetime,
    end_utc: dt.datetime,
    *,
    horario: str | None = None,
    holidays: Iterable[HolidayLike | dt.date] = (),
    tz_name: str | None = None,
) -> int:
    """Conta quantos segundos úteis transcorreram entre ``start_utc`` e ``end_utc``."""
    start_aware = _to_aware_utc(start_utc)
    end_aware = _to_aware_utc(end_utc)
    if end_aware <= start_aware:
        return 0

    tz = ZoneInfo(tz_name or settings.TIMEZONE)
    start_local = start_aware.astimezone(tz)
    end_local = end_aware.astimezone(tz)
    schedule = parse_business_schedule(horario)
    fixed_holidays, recurring_holidays = _build_holiday_sets(holidays)

    total_seconds = 0.0
    day = start_local.date()
    end_day = end_local.date()
    scanned = 0
    while day <= end_day and scanned < _MAX_CALENDAR_SCAN_DAYS:
        is_holiday = day in fixed_holidays or (day.month, day.day) in recurring_holidays
        if day.weekday() in schedule.weekdays and not is_holiday:
            for iv_start_t, iv_end_t in schedule.intervals:
                iv_start = dt.datetime.combine(day, iv_start_t, tzinfo=tz)
                iv_end = dt.datetime.combine(day, iv_end_t, tzinfo=tz)
                seg_start = iv_start if iv_start > start_local else start_local
                seg_end = iv_end if iv_end < end_local else end_local
                if seg_end > seg_start:
                    total_seconds += (seg_end - seg_start).total_seconds()
        day += dt.timedelta(days=1)
        scanned += 1

    return max(0, int(round(total_seconds)))


def extend_sla_due_at(
    current_due_utc: dt.datetime,
    paused_at_utc: dt.datetime,
    resumed_at_utc: dt.datetime,
    *,
    horario: str | None = None,
    holidays: Iterable[HolidayLike | dt.date] = (),
    tz_name: str | None = None,
) -> tuple[dt.datetime, int]:
    """Prorroga ``current_due_utc`` pelo tempo útil decorrido durante a pausa."""
    paused_seconds = count_business_seconds(
        paused_at_utc,
        resumed_at_utc,
        horario=horario,
        holidays=holidays,
        tz_name=tz_name,
    )
    if paused_seconds <= 0:
        return _to_aware_utc(current_due_utc).replace(tzinfo=None), 0
    new_due = add_business_duration(
        current_due_utc,
        dt.timedelta(seconds=paused_seconds),
        horario=horario,
        holidays=holidays,
        tz_name=tz_name,
    )
    return new_due, paused_seconds


def calculate_sla_due_at(
    start_utc: dt.datetime,
    sla_horas: int | None,
    *,
    horario: str | None = None,
    holidays: Iterable[HolidayLike | dt.date] = (),
    tz_name: str | None = None,
) -> dt.datetime | None:
    """Calcula o vencimento do SLA em UTC (naive) contando apenas horas úteis.

    Considera:
    - Dias e faixas de horário do expediente do departamento (``horario``)
    - Fuso horário configurado em ``settings.TIMEZONE`` (ex.: ``America/Sao_Paulo``)
    - Feriados nacionais, estaduais, municipais e pontos facultativos ativos
    """
    if sla_horas is None or sla_horas <= 0:
        return None
    return add_business_duration(
        start_utc,
        dt.timedelta(hours=sla_horas),
        horario=horario,
        holidays=holidays,
        tz_name=tz_name,
    )


def load_active_holidays(db, tenant_key: str = "default") -> list:
    """Carrega os feriados ativos do tenant para uso no cálculo de SLA."""
    from ..db.models import Holiday

    return list(
        db.scalars(
            select(Holiday).where(
                Holiday.tenant_key == (tenant_key or "default"),
                Holiday.ativo.is_(True),
            )
        )
    )


def compute_department_sla_due_at(
    db,
    *,
    start_utc: dt.datetime,
    department,
    tenant_key: str = "default",
) -> dt.datetime | None:
    """Atalho que busca os feriados do tenant e calcula o prazo útil para um departamento."""
    if department is None or department.sla_horas is None:
        return None
    holidays = load_active_holidays(db, tenant_key=tenant_key)
    return calculate_sla_due_at(
        start_utc,
        department.sla_horas,
        horario=department.horario,
        holidays=holidays,
    )
