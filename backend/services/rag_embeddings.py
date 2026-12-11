"""Dense semantic embedding generation & vector cosine similarity for LAVA RAG.

Supports:
1. Built-in deterministic multilingual dense embedding (`lava-multilingual-hash-384`):
   384-dimensional L2-normalized vector combining Indonesian/regional morphological tokens,
   bigrams, and character 3-5 grams so Indonesian geological terminology, affixes, and typos
   retrieve reliably with zero GPU/PyTorch overhead and 100% offline test determinism.
2. Optional Google Gemini embedding API (`text-embedding-004`) when `RAG_EMBEDDING_PROVIDER=gemini`
   and `GEMINI_API_KEY` is configured, with automatic fallback to local dense vectors.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from typing import Sequence

import requests

from core.config import settings

logger = logging.getLogger(__name__)

EMBEDDING_DIM = 384

_ID_STOPWORDS: frozenset[str] = frozenset({
    "yang", "dan", "di", "ke", "dari", "untuk", "pada", "dengan", "atau", "ini", "itu",
    "adalah", "sebagai", "oleh", "dalam", "akan", "tidak", "bisa", "dapat", "juga",
    "agar", "karena", "jika", "bila", "saat", "ketika", "serta", "telah", "sudah",
    "harus", "para", "tersebut", "antara", "sehingga", "namun", "tetapi", "melalui",
    "the", "and", "for", "with", "that", "this", "from", "are", "was",
})

_TOKEN_RE = re.compile(r"[0-9a-zA-ZÀ-ÿ]+")


def _stem_id(token: str) -> str:
    """Lightweight Indonesian affix normalizer for geological/disaster vocabulary."""
    w = token.lower()
    if len(w) <= 4:
        return w
    for suffix in ("nya", "kan", "lah", "kah", "pun", "an"):
        if w.endswith(suffix) and len(w) - len(suffix) >= 4:
            w = w[: -len(suffix)]
            break
    for prefix in ("meng", "meny", "mend", "ment", "mem", "men", "ber", "ter", "per", "pen", "pem", "di", "ke", "se"):
        if w.startswith(prefix) and len(w) - len(prefix) >= 4:
            w = w[len(prefix) :]
            break
    return w


def tokenize_for_rag(text: str) -> list[str]:
    """Produce normalized content tokens suitable for both dense embeddings and BM25."""
    raw_tokens = [m.group(0).lower() for m in _TOKEN_RE.finditer(text or "")]
    out: list[str] = []
    for tok in raw_tokens:
        if len(tok) <= 1 or tok in _ID_STOPWORDS:
            continue
        out.append(tok)
        stemmed = _stem_id(tok)
        if stemmed != tok and len(stemmed) >= 3:
            out.append(stemmed)
    return out


def _signed_hash_index(feature: str, dim: int = EMBEDDING_DIM) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    val = int.from_bytes(digest, "big")
    idx = val % dim
    sign = 1.0 if ((val >> 63) & 1) == 0 else -1.0
    return idx, sign


def _embed_local_single(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    vec = [0.0] * dim
    raw_tokens = [m.group(0).lower() for m in _TOKEN_RE.finditer(text or "")]
    content_tokens = [t for t in raw_tokens if len(t) > 1 and t not in _ID_STOPWORDS]
    if not content_tokens:
        content_tokens = raw_tokens
    if not content_tokens:
        return vec

    # 1. Word & stemmed unigram features (highest semantic weight)
    for tok in content_tokens:
        idx, sign = _signed_hash_index(f"w:{tok}", dim)
        vec[idx] += sign * 2.2
        stemmed = _stem_id(tok)
        if stemmed != tok:
            s_idx, s_sign = _signed_hash_index(f"s:{stemmed}", dim)
            vec[s_idx] += s_sign * 1.6

        # 2. Subword character 3-5 grams (robust to Indonesian affixes & typos)
        padded = f"<{tok}>"
        if len(padded) >= 4:
            for n in (3, 4):
                for pos in range(len(padded) - n + 1):
                    g_idx, g_sign = _signed_hash_index(f"g{n}:{padded[pos:pos + n]}", dim)
                    vec[g_idx] += g_sign * 0.45

    # 3. Adjacent word bigrams (captures multi-word phrases like "jalur evakuasi", "hujan abu")
    for i in range(len(content_tokens) - 1):
        bg = f"b:{content_tokens[i]}_{content_tokens[i + 1]}"
        b_idx, b_sign = _signed_hash_index(bg, dim)
        vec[b_idx] += b_sign * 1.8

    # L2 normalize
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0.0:
        vec = [round(v / norm, 6) for v in vec]
    return vec


def _embed_via_gemini(texts: Sequence[str]) -> tuple[list[list[float]], str] | None:
    api_key = settings.GEMINI_API_KEY
    if not api_key:
        return None
    model = settings.RAG_EMBEDDING_MODEL or "text-embedding-004"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents"
    try:
        payload = {
            "requests": [
                {
                    "model": f"models/{model}",
                    "content": {"parts": [{"text": t[:4000]}]},
                }
                for t in texts
            ]
        }
        resp = requests.post(url, params={"key": api_key}, json=payload, timeout=20)
        if resp.status_code != 200:
            logger.warning("[RAG_EMBED] Gemini embedding HTTP %s, falling back to local.", resp.status_code)
            return None
        data = resp.json()
        embeddings = data.get("embeddings") or []
        if len(embeddings) != len(texts):
            return None
        vectors = [[round(float(x), 6) for x in item.get("values", [])] for item in embeddings]
        if not all(vectors):
            return None
        return vectors, f"gemini:{model}"
    except Exception as exc:
        logger.warning("[RAG_EMBED] Gemini embedding failed (%s), falling back to local.", type(exc).__name__)
        return None


def generate_embeddings(texts: Sequence[str]) -> tuple[list[list[float]], str]:
    """Generate dense float vectors for a batch of texts, returning (vectors, model_name)."""
    if not texts:
        return [], settings.RAG_EMBEDDING_MODEL or "lava-multilingual-hash-384"

    if settings.RAG_EMBEDDING_PROVIDER == "gemini" and settings.GEMINI_API_KEY:
        cloud = _embed_via_gemini(texts)
        if cloud is not None:
            return cloud

    model_name = "lava-multilingual-hash-384"
    vectors = [_embed_local_single(t, EMBEDDING_DIM) for t in texts]
    return vectors, model_name


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Compute cosine similarity between two dense float vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for a, b in zip(vec_a, vec_b):
        dot += a * b
        norm_a += a * a
        norm_b += b * b
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    return dot / (math.sqrt(norm_a) * math.sqrt(norm_b))
