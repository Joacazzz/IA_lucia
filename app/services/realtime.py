import asyncio

from fastapi import WebSocket


class WSManager:
    def __init__(self) -> None:
        self._conns: dict[WebSocket, tuple[bool, str | None]] = {}

    async def connect(
        self,
        ws: WebSocket,
        *,
        is_admin: bool,
        departamento_chave: str | None,
    ) -> None:
        await ws.accept()
        self._conns[ws] = (is_admin, departamento_chave)

    def disconnect(self, ws: WebSocket) -> None:
        self._conns.pop(ws, None)

    async def broadcast(self, msg: dict) -> None:
        if not self._conns:
            return
        department = msg.get("departamento")
        conns = [
            ws
            for ws, (is_admin, own_department) in self._conns.items()
            if is_admin or (own_department is not None and own_department == department)
        ]
        if not conns:
            return
        results = await asyncio.gather(*(c.send_json(msg) for c in conns), return_exceptions=True)
        for c, r in zip(conns, results):
            if isinstance(r, Exception):
                self.disconnect(c)


manager = WSManager()
