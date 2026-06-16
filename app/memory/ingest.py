"""Memory ingestion — save to DB, queue background extraction, broadcast to SSE."""

import json
import logging
import uuid
from typing import Optional, List

import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.schema import Memory, Agent
from app.models.api import MemorySaveRequest, MemorySaveResponse
from app.embeddings import get_embedding

log = logging.getLogger("nexus.memory.ingest")


async def save_memory(
    db: AsyncSession,
    redis_client: aioredis.Redis,
    req: MemorySaveRequest,
) -> MemorySaveResponse:
    """Save a memory, attempt immediate embedding, queue LLM extraction, broadcast."""
    agent = await _ensure_agent(db, req.agent_id)

    meta = dict(req.metadata)
    if req.tags:
        meta["tags"] = req.tags

    # Bump importance for lesson type
    importance = req.importance
    if req.memory_type == "lesson" and importance < 0.8:
        importance = 0.9

    embedding = await get_embedding(req.content)

    memory = Memory(
        id=uuid.uuid4(),
        agent_id=agent.id if agent else None,
        content=req.content,
        memory_type=req.memory_type or "observation",
        embedding=embedding,
        importance=importance,
        metadata_=meta,
    )
    db.add(memory)
    await db.commit()
    await db.refresh(memory)

    extraction_queued = False
    if redis_client:
        try:
            job = {
                "memory_id": str(memory.id),
                "agent_id": req.agent_id,
                "content": req.content,
                "importance": importance,
                "needs_embedding": embedding is None,
                "needs_classification": req.memory_type is None,
            }
            await redis_client.rpush("nexus:extract", json.dumps(job))
            extraction_queued = True
        except Exception as e:
            log.warning("Failed to queue extraction: %s", e)

    # Broadcast to SSE clients
    try:
        from app import broadcaster
        await broadcaster.broadcast("memory", {
            "id": str(memory.id),
            "content": req.content[:200],
            "memory_type": memory.memory_type,
            "agent_name": req.agent_id,
            "importance": importance,
        })
    except Exception:
        pass

    return MemorySaveResponse(
        id=str(memory.id),
        classified_type=memory.memory_type,
        extraction_queued=extraction_queued,
    )


async def _ensure_agent(db: AsyncSession, name: str) -> Optional[Agent]:
    try:
        result = await db.execute(text("SELECT id FROM agents WHERE name = :name"), {"name": name})
        row = result.fetchone()
        if row:
            a = Agent()
            a.id = row.id
            return a

        a = Agent(name=name, metadata_={})
        db.add(a)
        await db.commit()
        await db.refresh(a)
        return a
    except Exception as e:
        log.warning("Agent ensure failed for %s: %s", name, e)
        return None


async def bump_access(db: AsyncSession, memory_ids: List[str]):
    """Increment access_count + importance boost for recalled memories."""
    if not memory_ids:
        return
    try:
        await db.execute(
            text("""
                UPDATE memories
                SET access_count = access_count + 1,
                    accessed_at = NOW(),
                    importance = LEAST(1.0, importance + 0.01)
                WHERE id = ANY(CAST(:ids AS uuid[]))
            """),
            {"ids": memory_ids},
        )
        await db.commit()
    except Exception as e:
        log.debug("Access bump failed: %s", e)
