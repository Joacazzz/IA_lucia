import asyncio

from fastapi import WebSocket


class WSManager:
    def __init__(self) -> None:
        self._conns: dict[WebSocket, tuple[bool, str | None, int]] = {}

    async def connect(
        self,
        ws: WebSocket,
        *,
        is_admin: bool,
        departamento_chave: str | None,
        user_id: int,
    ) -> None:
        await ws.accept()
        self._conns[ws] = (is_admin, departamento_chave, user_id)

    def disconnect(self, ws: WebSocket) -> None:
        self._conns.pop(ws, None)

    async def broadcast(self, msg: dict) -> None:
        if not self._conns:
            return
        departments = set(msg.get("departamentos") or [msg.get("departamento")])
        opener_id = msg.get("criado_por_user_id")
        conns = [
            ws
            for ws, (is_admin, own_department, user_id) in self._conns.items()
            if is_admin
            or user_id == opener_id
            or (own_department is not None and own_department in departments)
        ]
        if not conns:
            return
        results = await asyncio.gather(*(c.send_json(msg) for c in conns), return_exceptions=True)
        for c, r in zip(conns, results):
            if isinstance(r, Exception):
                self.disconnect(c)


manager = WSManager()
