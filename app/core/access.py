from sqlalchemy import false

from ..db.models import Protocol


def protocol_filter(user: dict):
    if user.get("papel") == "admin":
        return []
    department = user.get("departamento_chave")
    return [Protocol.departamento_chave == department] if department else [false()]
