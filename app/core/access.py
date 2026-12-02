from sqlalchemy import or_

from ..db.models import Protocol


def protocol_filter(user: dict):
    if user.get("papel") == "admin":
        return []
    department = user.get("departamento_chave")
    conditions = [Protocol.criado_por_user_id == user["id"]]
    if department:
        conditions.append(Protocol.departamento_origem_chave == department)
        conditions.append(Protocol.departamento_chave == department)
    return [or_(*conditions)]
