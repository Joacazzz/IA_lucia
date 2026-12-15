"""Armazenamento em memória de curto prazo (efêmera por escopo com TTL)."""
import datetime as dt
import threading
from typing import Optional

from ...core.config import settings
from ...core.time import utcnow


class ShortTermMemoryStore:
    """Memória efêmera por (tenant, usuário, tipo de escopo, id de escopo) com TTL."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, int, str, str], list[dict]] = {}
        self._seq = 0

    def _prune_locked(self, key: tuple[str, int, str, str], now: dt.datetime) -> list[dict]:
        ttl = dt.timedelta(seconds=max(60, int(settings.MEMORY_SHORT_TERM_TTL_SECONDS)))
        items = self._buckets.get(key, [])
        fresh = [item for item in items if now - item["_ts"] <= ttl]
        if fresh:
            self._buckets[key] = fresh[-int(settings.MEMORY_SHORT_TERM_MAX_ITEMS):]
        else:
            self._buckets.pop(key, None)
        return self._buckets.get(key, [])

    def append(
        self,
        *,
        tenant_key: str,
        user_id: int,
        scope_type: str,
        scope_id: str,
        role: str,
        conteudo: str,
        canal: str = "http",
        metadata: Optional[dict] = None,
    ) -> dict:
        now = utcnow()
        key = (tenant_key, user_id, scope_type, scope_id)
        with self._lock:
            self._seq += 1
            entry = {
                "id": f"st-{self._seq}",
                "role": role,
                "conteudo": conteudo.strip(),
                "canal": canal,
                "scope_type": scope_type,
                "scope_id": scope_id,
                "metadata": metadata or {},
                "criado_em": now,
                "_ts": now,
            }
            current = self._prune_locked(key, now)
            current.append(entry)
            self._buckets[key] = current[-int(settings.MEMORY_SHORT_TERM_MAX_ITEMS):]
            return {k: v for k, v in entry.items() if k != "_ts"}

    def list_items(
        self,
        *,
        tenant_key: str,
        user_id: int,
        scope_type: str,
        scope_id: str,
    ) -> list[dict]:
        now = utcnow()
        key = (tenant_key, user_id, scope_type, scope_id)
        with self._lock:
            items = self._prune_locked(key, now)
            return [{k: v for k, v in item.items() if k != "_ts"} for item in items]

    def clear(
        self,
        *,
        tenant_key: str,
        user_id: int,
        scope_type: str,
        scope_id: str,
    ) -> int:
        key = (tenant_key, user_id, scope_type, scope_id)
        with self._lock:
            removed = len(self._buckets.pop(key, []))
            return removed

    def reset_all(self) -> None:
        with self._lock:
            self._buckets.clear()


short_term_memory = ShortTermMemoryStore()
