import datetime as dt
import re
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, PlainSerializer

Status = Literal["Aberto", "Em andamento", "Resolvido", "Cancelado"]
WorkflowState = Literal[
    "ABERTO",
    "AGUARDANDO_DADO",
    "EM_EXECUCAO",
    "BLOQUEADO",
    "CONCLUIDO",
]
TriggerType = Literal["user", "ia", "worker", "approval", "webhook"]
ApprovalAction = Literal[
    "encerrar_protocolo_critico",
    "notificacao_externa",
    "alterar_configuracao",
]
ApprovalStatus = Literal["PENDENTE", "APROVADA", "REJEITADA"]
MemoryScopeType = Literal["usuario", "departamento", "protocolo", "global"]
MemoryCategory = Literal["fato", "decisao", "preferencia", "pendencia", "resumo"]
SnapshotTrigger = Literal["pausado", "encerrado", "manual"]
PresenceStatus = Literal[
    "disponivel",
    "ausente",
    "volto_ja",
    "horario_almoco",
    "em_reuniao",
    "home_office",
]
HolidayType = Literal["nacional", "estadual", "municipal", "ponto_facultativo"]
ProtocolPriority = Literal["baixa", "normal", "alta", "critica"]
TemplateFieldType = Literal["text", "textarea", "select", "number", "date"]
NotificationSeverity = Literal["info", "warning", "critical", "success"]

_SAFE_PHOTO_RE = re.compile(
    r"^(data:image/(png|jpeg|jpg|webp);base64,[A-Za-z0-9+/=]+|https://[^\s]+)$"
)


def _validate_foto_perfil(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Foto de perfil inválida.")
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > 500_000:
        raise ValueError("A foto de perfil excede o tamanho máximo permitido.")
    if not _SAFE_PHOTO_RE.match(cleaned):
        raise ValueError("Formato de imagem inválido. Utilize PNG, JPG, WebP ou URL HTTPS.")
    return cleaned


def _normalize_email(value):
    return value.strip().lower() if isinstance(value, str) else value


def _strip_optional(value):
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    return value


def _normalize_cpf(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("CPF inválido.")
    digits = re.sub(r"\D", "", value)
    if len(digits) != 11 or len(set(digits)) == 1:
        raise ValueError("CPF inválido.")
    for check_pos in (9, 10):
        total = sum(int(digits[i]) * (check_pos + 1 - i) for i in range(check_pos))
        expected = (total * 10) % 11
        if expected == 10:
            expected = 0
        if int(digits[check_pos]) != expected:
            raise ValueError("CPF inválido.")
    return digits


def _normalize_telefone(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Informe um telefone válido com DDD.")
    digits = re.sub(r"\D", "", value)
    if len(digits) not in (10, 11):
        raise ValueError("Informe um telefone válido com DDD (10 ou 11 dígitos).")
    return digits


def _utc_iso(v: Optional[dt.datetime]) -> Optional[str]:
    # O banco guarda UTC sem fuso. Sem o offset o navegador interpreta como horário
    # local e mostra a data com 3 h de diferença.
    if v is None:
        return None
    if v.tzinfo is None:
        v = v.replace(tzinfo=dt.timezone.utc)
    return v.isoformat()


UtcDateTime = Annotated[dt.datetime, PlainSerializer(_utc_iso, return_type=Optional[str])]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)
