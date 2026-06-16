"""Agent routes — context and learning."""

from typing import Optional
from fastapi import APIRouter, Request, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models.api import AgentLearnRequest, MemorySaveRequest, MemorySaveResponse, AgentContextResponse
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
