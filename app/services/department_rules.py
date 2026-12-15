"""Regras compartilhadas de validação e controle de campos editáveis de departamentos."""
from __future__ import annotations

from typing import Iterable

from fastapi import HTTPException
from pydantic import ValidationError

from ..core.rbac import is_master
from ..schemas import DepartamentoUpdate

DEPARTMENT_MASTER_ONLY_FIELDS = frozenset({
    "nome",
    "icone",
    "ramal",
    "email",
    "horario",
    "descricao",
    "ativo",
})

DEPARTMENT_CONFIG_ALLOWED_FIELDS = DEPARTMENT_MASTER_ONLY_FIELDS | frozenset({
    "sla_horas",
    "auto_atribuicao",
})


def ensure_department_master_permission(
    user: dict,
    fields: Iterable[str],
    detail: str,
) -> None:
    """Garante que apenas MASTER altere campos cadastrais do departamento."""
    if (DEPARTMENT_MASTER_ONLY_FIELDS & set(fields)) and not is_master(user):
        raise HTTPException(403, detail)


def validate_department_update_fields(
    fields: dict,
    *,
    check_auto_atribuicao_none: bool = True,
) -> None:
    """Valida restrições de nulidade e preenchimento em atualizações de departamento."""
    if "nome" in fields and (fields["nome"] is None or not fields["nome"].strip()):
        raise HTTPException(400, "O nome do departamento não pode ficar vazio.")
    if "ativo" in fields and fields["ativo"] is None:
        raise HTTPException(400, "O campo ativo não pode ser nulo.")
    if check_auto_atribuicao_none and "auto_atribuicao" in fields and fields["auto_atribuicao"] is None:
        raise HTTPException(400, "O campo auto_atribuicao não pode ser nulo.")


def sanitize_department_config_payload(payload: dict) -> dict:
    """Valida o payload de alteração de setor pelo mesmo schema do PATCH (anti mass-assignment)."""
    unknown = set(payload or {}) - DEPARTMENT_CONFIG_ALLOWED_FIELDS
    if unknown:
        raise HTTPException(400, f"Campos não permitidos na configuração: {', '.join(sorted(unknown))}.")
    try:
        validated = DepartamentoUpdate.model_validate(payload or {})
    except ValidationError as exc:
        raise HTTPException(422, "Payload de configuração inválido.") from exc
    cleaned = validated.model_dump(exclude_unset=True, include=set(DEPARTMENT_CONFIG_ALLOWED_FIELDS))
    validate_department_update_fields(cleaned, check_auto_atribuicao_none=False)
    return cleaned
