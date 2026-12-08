import asyncio
from typing import Iterable

from fastapi import WebSocket


class WSManager:
    def __init__(self) -> None:
        self._conns: dict[WebSocket, tuple[bool, str | None, int, str]] = {}
        self.active_connections: dict[int, list[WebSocket]] = {}

    def is_user_online(self, user_id: int) -> bool:
        return bool(self.active_connections.get(user_id))

    def online_user_ids(self) -> set[int]:
        return {uid for uid, sockets in self.active_connections.items() if sockets}

    async def connect(
        self,
        ws: WebSocket,
        *,
        is_admin: bool,
        departamento_chave: str | None,
        user_id: int,
        tenant_key: str = "default",
    ) -> bool:
        await ws.accept()
        was_online = self.is_user_online(user_id)
        self._conns[ws] = (is_admin, departamento_chave, user_id, tenant_key)
        self.active_connections.setdefault(user_id, []).append(ws)
        return not was_online

    def disconnect(self, ws: WebSocket) -> tuple[int | None, str | None, bool]:
        meta = self._conns.pop(ws, None)
        if not meta:
            return None, None, False
        _, _, user_id, tenant_key = meta
        sockets = self.active_connections.get(user_id)
        if sockets and ws in sockets:
            sockets.remove(ws)
        became_offline = False
        if not sockets:
            self.active_connections.pop(user_id, None)
            became_offline = True
        return user_id, tenant_key, became_offline

    async def disconnect_user(self, user_id: int) -> None:
        connections = list(self.active_connections.get(user_id, []))
        if not connections:
            return
        await asyncio.gather(
            *(ws.close(code=4401, reason="Sessão invalidada") for ws in connections),
            return_exceptions=True,
        )
        for ws in connections:
            self.disconnect(ws)

    async def send_to_users(self, user_ids: Iterable[int], msg: dict) -> None:
        target_sockets: list[WebSocket] = []
        for uid in set(user_ids):
            target_sockets.extend(self.active_connections.get(uid, []))
        if not target_sockets:
            return
        results = await asyncio.gather(
            *(ws.send_json(msg) for ws in target_sockets),
            return_exceptions=True,
        )
        for ws, res in zip(target_sockets, results):
            if isinstance(res, Exception):
                self.disconnect(ws)

    async def broadcast_presence(
        self,
        *,
        user_id: int,
        is_online: bool,
        tenant_key: str = "default",
    ) -> None:
        conns = [
            ws
            for ws, (_, _, connected_uid, conn_tenant) in self._conns.items()
            if conn_tenant == tenant_key and connected_uid != user_id
        ]
        if not conns:
            return
        payload = {
            "tipo": "chat_presence",
            "type": "chat_presence",
            "user_id": user_id,
            "is_online": is_online,
        }
        results = await asyncio.gather(
            *(ws.send_json(payload) for ws in conns),
            return_exceptions=True,
        )
        for ws, res in zip(conns, results):
            if isinstance(res, Exception):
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
