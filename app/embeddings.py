"""Embedding generation — degrades gracefully if no API key is set.
Includes Redis-based cache to avoid redundant API calls."""

import hashlib
import logging
from typing import Optional, List
from app.config import settings

log = logging.getLogger("nexus.embeddings")

_client = None
_redis = None


def _openai():
    global _client
    if _client is None and settings.openai_api_key:
        from openai import AsyncOpenAI
        _client = AsyncOpenAI(api_key=settings.openai_api_key)
    return _client


async def _get_redis():
    """Lazy Redis connection for embedding cache."""
    global _redis
    if _redis is None:
        try:
            import redis.asyncio as aioredis
            _redis = aioredis.from_url(settings.redis_url, socket_connect_timeout=2)
        except Exception:
            pass
    return _redis


def _cache_key(text: str) -> str:
    """Stable cache key based on text prefix + model."""
    prefix = text.strip().lower()[:200]
    h = hashlib.md5(prefix.encode()).hexdigest()
    return f"emb:{settings.embedding_model}:{h}"


async def get_embedding(text: str) -> Optional[List[float]]:
    """Generate a text embedding. Returns None if no provider is configured.
    Caches results in Redis for 24 hours to avoid redundant API calls."""
    cache_key = _cache_key(text)

    # Check Redis cache first
    try:
        r = await _get_redis()
        if r:
            cached = await r.get(cache_key)
            if cached:
                import json
                return json.loads(cached)
    except Exception:
        pass

    # Generate embedding via API
    client = _openai()
    if client is None:
        return None
    try:
        resp = await client.embeddings.create(
            input=[text.replace("\n", " ")[:8000]],
            model=settings.embedding_model,
        )
        embedding = resp.data[0].embedding

        # Cache in Redis for 24 hours
        try:
            if _redis:
                import json
                await _redis.setex(cache_key, 86400, json.dumps(embedding))
        except Exception:
            pass

        return embedding
    except Exception as e:
        log.warning("Embedding failed: %s", e)
        return None
