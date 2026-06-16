"""Embedding generation — degrades gracefully if no API key is set."""

import logging
from typing import Optional, List
from app.config import settings

log = logging.getLogger("nexus.embeddings")

_client = None


def _openai():
    global _client
    if _client is None and settings.openai_api_key:
        from openai import AsyncOpenAI
        _client = AsyncOpenAI(api_key=settings.openai_api_key)
    return _client


async def get_embedding(text: str) -> Optional[List[float]]:
    """Generate a text embedding. Returns None if no provider is configured."""
    client = _openai()
    if client is None:
        return None
    try:
        resp = await client.embeddings.create(
            input=[text.replace("\n", " ")[:8000]],
            model=settings.embedding_model,
        )
        return resp.data[0].embedding
    except Exception as e:
        log.warning("Embedding failed: %s", e)
        return None
