"""Helpers de tokenização e geração de embeddings determinísticos para memória contextual."""
import hashlib
import math
import re
import unicodedata
from typing import Optional

from ...core.config import settings

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")


def _normalize_text(text: str) -> str:
    folded = unicodedata.normalize("NFKD", (text or "").casefold())
    return "".join(ch for ch in folded if not unicodedata.combining(ch))


def compute_text_embedding(text: str, dims: Optional[int] = None) -> list[float]:
    """Gera vetor normalizado determinístico (unigramas + trigramas) para busca semântica."""
    size = dims or settings.MEMORY_EMBEDDING_DIMS
    vec = [0.0] * size
    normalized = _normalize_text(text)
    tokens = _TOKEN_RE.findall(normalized)
    if not tokens:
        return vec

    features: list[tuple[str, float]] = []
    for token in tokens:
        features.append((f"w:{token}", 1.5))
        if len(token) >= 4:
            for idx in range(len(token) - 2):
                features.append((f"g:{token[idx:idx + 3]}", 0.5))

    for feat, weight in features:
        digest = hashlib.sha256(feat.encode("utf-8")).digest()
        bucket = int.from_bytes(digest[:4], "big") % size
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[bucket] += sign * weight

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [round(v / norm, 6) for v in vec]
    return vec


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))
