def protocol_filter(user: dict, filters: dict | None = None) -> dict:
    query = dict(filters or {})
    if user.get("papel") == "admin":
        return query

    department = user.get("departamento_chave")
    requested_department = query.get("departamento_chave")
    if not department or (
        requested_department is not None and requested_department != department
    ):
        query["id"] = {"$in": []}
    else:
        query["departamento_chave"] = department
    return query
