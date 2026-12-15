"""Motor de memória contextual (curto vs. longo prazo), isolamento rigoroso e snapshots."""
from .embeddings import compute_text_embedding, cosine_similarity
from .long_term import (
    create_long_term_memory,
    memory_scope_conditions,
    search_long_term_memories,
    snapshot_scope_conditions,
    validate_scope_access,
)
from .service import MemoryService
from .short_term import ShortTermMemoryStore, short_term_memory
from .snapshots import generate_protocol_snapshot, generate_scoped_snapshot

__all__ = [
    "MemoryService",
    "ShortTermMemoryStore",
    "compute_text_embedding",
    "cosine_similarity",
    "create_long_term_memory",
    "generate_protocol_snapshot",
    "generate_scoped_snapshot",
    "memory_scope_conditions",
    "search_long_term_memories",
    "short_term_memory",
    "snapshot_scope_conditions",
    "validate_scope_access",
]
