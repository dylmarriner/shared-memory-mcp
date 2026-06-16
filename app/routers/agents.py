"""Agent routes — context and learning."""

from typing import Optional
from fastapi import APIRouter, Request, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models.api import AgentLearnRequest, MemorySaveRequest, MemorySaveResponse, AgentContextResponse, AgentTransferResponse
from app.agents.peer import get_or_create
from app.agents.context import get_context
from app.memory.ingest import save_memory

router = APIRouter()


@router.get("/{agent_id}/context", response_model=AgentContextResponse)
async def agent_context(
    agent_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    tokens: int = Query(default=2000, ge=100, le=16000),
    search_query: Optional[str] = Query(default=None),
):
    await get_or_create(db, agent_id)
    return await get_context(db, agent_id, token_budget=tokens, search_query=search_query)


@router.post("/{agent_id}/learn", response_model=MemorySaveResponse)
async def agent_learn(
    agent_id: str,
    body: AgentLearnRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    req = MemorySaveRequest(
        content=body.content,
        agent_id=agent_id,
        memory_type=body.memory_type,
        importance=body.importance,
        metadata=body.metadata,
        tags=body.tags,
    )
    return await save_memory(db, request.app.state.redis, req)


@router.post("/{from_agent}/transfer/{to_agent}", response_model=AgentTransferResponse)
async def transfer_agent_knowledge(
    from_agent: str,
    to_agent: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=10, ge=1, le=50),
):
    """Copy recent high-value memories from one agent to another."""
    await get_or_create(db, from_agent)
    await get_or_create(db, to_agent)

    rows = await db.execute(text("""
        SELECT m.content, m.memory_type, m.importance, m.metadata
        FROM memories m
        JOIN agents a ON a.id = m.agent_id
        WHERE a.name = :from_agent
        ORDER BY m.importance DESC, m.created_at DESC
        LIMIT :limit
    """), {"from_agent": from_agent, "limit": limit})

    transferred_ids: list[str] = []
    for row in rows.fetchall():
        metadata = dict(row.metadata or {})
        tags = list(metadata.get("tags") or [])
        if "transferred" not in tags:
            tags.append("transferred")
        metadata.update({"transferred_from": from_agent, "tags": tags})
        req = MemorySaveRequest(
            content=row.content,
            agent_id=to_agent,
            memory_type=row.memory_type,
            importance=min(1.0, float(row.importance or 0.5) + 0.05),
            metadata=metadata,
            tags=tags,
        )
        saved = await save_memory(db, request.app.state.redis, req)
        transferred_ids.append(saved.id)

    return AgentTransferResponse(
        from_agent=from_agent,
        to_agent=to_agent,
        transferred=len(transferred_ids),
        memory_ids=transferred_ids,
    )
