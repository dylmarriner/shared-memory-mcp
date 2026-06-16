"""Admin and health routes."""

from fastapi import APIRouter, Request, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models.api import HealthResponse
from app.memory.consolidate import consolidate

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health(request: Request, db: AsyncSession = Depends(get_db)):
    components: dict[str, bool] = {}

    try:
        await db.execute(text("SELECT 1"))
        components["postgres"] = True
    except Exception:
        components["postgres"] = False

    try:
        await request.app.state.redis.ping()
        components["redis"] = True
    except Exception:
        components["redis"] = False

    s = request.app.state.settings
    components["embeddings"] = bool(s.openai_api_key)
    components["llm"] = bool(s.openai_api_key or s.anthropic_api_key)

    return HealthResponse(healthy=components["postgres"], components=components)


@router.post("/admin/consolidate")
async def trigger_consolidate(db: AsyncSession = Depends(get_db)):
    stats = await consolidate(db)
    return {"success": True, "stats": stats}
