from sqlalchemy import or_

from ..core.rbac import has_queue_access, is_admin_or_master
from ..db.models import Protocol


def protocol_filter(user: dict):
    tenant = user.get("tenant_key") or "default"
    base = [Protocol.tenant_key == tenant]
    perms = set(user.get("permissoes") or [])
    if is_admin_or_master(user) or "protocolos.read_all" in perms:
        return base
    # Trava 3 (Row-Level): USER vê estritamente os protocolos criados por ele.
    if user.get("papel") == "user" or (
        not has_queue_access(user)
        and "protocolos.update" not in perms
    ):
        return [*base, Protocol.criado_por_user_id == user["id"]]
    # OPERATOR (e atendente legado) acessa a fila operacional do setor + próprios protocolos.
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
