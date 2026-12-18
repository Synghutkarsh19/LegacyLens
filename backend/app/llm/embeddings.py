from __future__ import annotations

import hashlib
import math
import re
from typing import List, Optional

import httpx
import numpy as np

from app.config import settings

LOCAL_EMBED_DIM = 384
_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+")


def _split_identifier(token: str) -> List[str]:
    """Split camelCase / PascalCase / snake_case identifiers into subtokens."""
    parts = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", token).replace("_", " ").lower().split()
    out = [token.lower()]
    out.extend(p for p in parts if len(p) >= 2)
    return out


def local_hash_embed(text: str, dim: int = LOCAL_EMBED_DIM) -> np.ndarray:
    """
    Deterministic, zero-network signed feature-hashing embedding over code tokens,
    camelCase subtokens, and character 3-grams.
    """
    vec = np.zeros(dim, dtype=np.float32)
    if not text:
        return vec

    raw_tokens = _TOKEN_RE.findall(text[:12000])
    features: List[str] = []
    for tok in raw_tokens:
        subtokens = _split_identifier(tok)
        features.extend(subtokens)
        low = tok.lower()
        if len(low) >= 4:
            for i in range(len(low) - 2):
                features.append("3g:" + low[i : i + 3])

    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        h = int.from_bytes(digest[:4], "little")
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        idx = h % dim
        vec[idx] += sign

    norm = float(np.linalg.norm(vec))
    if norm > 0.0:
        vec /= norm
    return vec


def embed_text_sync(
    text: str,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    strict_local_only: Optional[bool] = None,
) -> np.ndarray:
    """Compute a normalized float32 embedding vector using the configured provider."""
    prov = (provider or settings.embedding_provider or "local_hash").lower()
    mdl = model or settings.embedding_model
    strict = settings.strict_local_only if strict_local_only is None else strict_local_only

    if strict and prov in ("openai", "gemini"):
        prov = "ollama" if prov == "openai" else "local_hash"

    if prov == "ollama":
        try:
            resp = httpx.post(
                f"{settings.ollama_base_url.rstrip('/')}/api/embeddings",
                json={"model": mdl, "prompt": text[:8000]},
                timeout=15.0,
            )
            resp.raise_for_status()
            emb = resp.json().get("embedding")
            if emb:
                arr = np.asarray(emb, dtype=np.float32)
                norm = float(np.linalg.norm(arr))
                return arr / norm if norm > 0 else arr
        except Exception:
            pass
        return local_hash_embed(text)

    if prov == "openai" and settings.openai_api_key and not strict:
        try:
            resp = httpx.post(
                "https://api.openai.com/v1/embeddings",
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                json={"model": mdl or "text-embedding-3-small", "input": text[:8000]},
                timeout=20.0,
            )
            resp.raise_for_status()
            emb = resp.json()["data"][0]["embedding"]
            arr = np.asarray(emb, dtype=np.float32)
            norm = float(np.linalg.norm(arr))
            return arr / norm if norm > 0 else arr
        except Exception:
            pass
        return local_hash_embed(text)

    if prov == "gemini" and settings.gemini_api_key and not strict:
        try:
            gem_model = mdl if mdl.startswith("text-embedding") else "text-embedding-004"
            resp = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{gem_model}:embedContent",
                params={"key": settings.gemini_api_key},
                json={"content": {"parts": [{"text": text[:8000]}]}},
                timeout=20.0,
            )
            resp.raise_for_status()
            emb = resp.json()["embedding"]["values"]
            arr = np.asarray(emb, dtype=np.float32)
            norm = float(np.linalg.norm(arr))
            return arr / norm if norm > 0 else arr
        except Exception:
            pass
        return local_hash_embed(text)

    return local_hash_embed(text)


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    if a.size == 0 or b.size == 0 or a.shape != b.shape:
        return 0.0
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0.0 or math.isnan(denom):
        return 0.0
    return float(np.dot(a, b) / denom)
