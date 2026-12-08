import asyncio

from fastapi import WebSocket


class WSManager:
    def __init__(self) -> None:
        self._conns: dict[WebSocket, tuple[bool, str | None, int, str]] = {}

    async def connect(
        self,
        ws: WebSocket,
        *,
        is_admin: bool,
        departamento_chave: str | None,
        user_id: int,
        tenant_key: str = "default",
    ) -> None:
        await ws.accept()
        self._conns[ws] = (is_admin, departamento_chave, user_id, tenant_key)

    def disconnect(self, ws: WebSocket) -> None:
        self._conns.pop(ws, None)

    async def disconnect_user(self, user_id: int) -> None:
        connections = [
            ws for ws, (_, _, connected_user_id, _) in self._conns.items()
            if connected_user_id == user_id
        ]
        if not connections:
            return
        await asyncio.gather(
            *(ws.close(code=4401, reason="Sessão invalidada") for ws in connections),
            return_exceptions=True,
        )
        for ws in connections:
            self.disconnect(ws)

    async def broadcast(self, msg: dict) -> None:
        if not self._conns:
            return
        departments = set(msg.get("departamentos") or [msg.get("departamento")])
        opener_id = msg.get("criado_por_user_id")
        msg_tenant = msg.get("tenant_key")
        conns = [
            ws
            for ws, (is_admin, own_department, user_id, tenant_key) in self._conns.items()
            if (msg_tenant is None or tenant_key == msg_tenant)
            and (
                is_admin
                or user_id == opener_id
                or (own_department is not None and own_department in departments)
            )
        ]
        if not conns:
            return
        results = await asyncio.gather(
            *(
                c.send_json(self._message_for_user(msg, self._conns[c][2]))
                for c in conns
            ),
            return_exceptions=True,
        )
        for c, r in zip(conns, results):
            if isinstance(r, Exception):
                self.disconnect(c)

    @staticmethod
    def _message_for_user(msg: dict, user_id: int) -> dict:
        message = {
            key: value
            for key, value in msg.items()
            if key != "mencionados_user_ids"
        }
        if user_id in msg.get("mencionados_user_ids", []):
            message["tipo"] = "nova_mencao"
            message["mensagem"] = (
                f"{msg.get('ator_nome', 'Alguém')} mencionou você "
                f"no protocolo {msg.get('protocolo', '')}."
            )
        return message


manager = WSManager()
