"""Memory routes — save, recall, reflect."""

import asyncio
from fastapi import APIRouter, Request, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db, SessionLocal
from app.models.api import (
    MemorySaveRequest, MemorySaveResponse,
    MemoryRecallRequest, MemoryRecallResponse,
    MemoryReflectRequest, MemoryReflectResponse,
)
from app.memory.ingest import save_memory, bump_access
from app.memory.reflect import reflect as do_reflect
from app.search.vector import vector_search
from app.search.lexical import lexical_search
from app.search.graph import graph_search
from app.search.temporal import temporal_search
from app.search.fusion import reciprocal_rank_fusion

router = APIRouter()


async def _search_in_own_session(fn, *args):
    """Run a search function with its own isolated DB session."""
    async with SessionLocal() as db:
        return await fn(db, *args)


@router.post("/save", response_model=MemorySaveResponse)
async def save(body: MemorySaveRequest, request: Request, db: AsyncSession = Depends(get_db)):
    return await save_memory(db, request.app.state.redis, body)


@router.post("/recall", response_model=MemoryRecallResponse)
async def recall(body: MemoryRecallRequest):
    modes = body.search_modes or ["vector", "lexical", "graph", "temporal"]

    tasks = []
    used: list[str] = []

    if "vector" in modes:
        tasks.append(_search_in_own_session(
            vector_search, body.query, body.agent_id, body.memory_types, body.limit * 2
        ))
        used.append("vector")
    if "lexical" in modes:
        tasks.append(_search_in_own_session(
            lexical_search, body.query, body.agent_id, body.memory_types, body.limit * 2
        ))
        used.append("lexical")
    if "graph" in modes:
        tasks.append(_search_in_own_session(
            graph_search, body.query, body.agent_id, body.limit
        ))
        used.append("graph")
    if "temporal" in modes:
        tasks.append(_search_in_own_session(
            temporal_search, body.query, body.agent_id, body.memory_types, body.limit
        ))
        used.append("temporal")

    raw = await asyncio.gather(*tasks, return_exceptions=True)
    lists = [r for r in raw if not isinstance(r, Exception) and r]
    fused = reciprocal_rank_fusion(lists)[: body.limit]

    if fused:
        asyncio.create_task(_bump_async([m.id for m in fused]))

    return MemoryRecallResponse(results=fused, total=len(fused), modes_used=used)


async def _bump_async(ids: list[str]):
    async with SessionLocal() as db:
        await bump_access(db, ids)


@router.post("/reflect", response_model=MemoryReflectResponse)
async def reflect_endpoint(body: MemoryReflectRequest):
    vec, lex = await asyncio.gather(
        _search_in_own_session(vector_search, body.query, body.agent_id, None, 12),
        _search_in_own_session(lexical_search, body.query, body.agent_id, None, 8),
        return_exceptions=True,
    )
    all_results = []
    if not isinstance(vec, Exception):
        all_results.extend(vec)
    if not isinstance(lex, Exception):
        all_results.extend(lex)
    fused = reciprocal_rank_fusion([all_results])[:15]
    return await do_reflect(body, fused)
