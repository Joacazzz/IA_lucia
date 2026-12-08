from sqlalchemy import or_

from ..db.models import Protocol


def protocol_filter(user: dict):
    tenant = user.get("tenant_key") or "default"
    base = [Protocol.tenant_key == tenant]
    if user.get("papel") == "admin":
        return base
    department = user.get("departamento_chave")
    conditions = [Protocol.criado_por_user_id == user["id"]]
    if department:
        conditions.append(Protocol.departamento_origem_chave == department)
        conditions.append(Protocol.departamento_chave == department)
        conditions.append(Protocol.departamento_proximo_chave == department)
        conditions.append(Protocol.departamento_anterior_chave == department)
    return [*base, or_(*conditions)]


def protocol_departments(protocol) -> set[str]:
    return {
        department
        for department in (
            protocol.departamento_origem_chave,
            protocol.departamento_chave,
            protocol.departamento_proximo_chave,
            protocol.departamento_anterior_chave,
        )
        if department
    }
