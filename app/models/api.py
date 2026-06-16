from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime

MEMORY_TYPES = ["world", "experience", "observation", "preference", "lesson"]


class MemorySaveRequest(BaseModel):
    content: str
    agent_id: str = "default"
    memory_type: Optional[str] = None
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    metadata: Dict[str, Any] = {}
    tags: List[str] = []


class MemoryRecallRequest(BaseModel):
    query: str
    agent_id: Optional[str] = None
    memory_types: List[str] = []
    limit: int = Field(default=10, ge=1, le=100)
    search_modes: List[str] = ["vector", "lexical", "graph", "temporal"]


class MemoryReflectRequest(BaseModel):
    query: str
    agent_id: Optional[str] = None
    context: Optional[str] = None
    depth: str = "mid"


class AgentLearnRequest(BaseModel):
    content: str
    memory_type: Optional[str] = None
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    metadata: Dict[str, Any] = {}
    tags: List[str] = []


class MemoryResult(BaseModel):
    id: str
    content: str
    score: float = 0.0
    memory_type: str = "observation"
    agent_id: Optional[str] = None
    agent_name: Optional[str] = None
    importance: float = 0.5
    access_count: int = 0
    confirmed_count: int = 0
    contradicted_count: int = 0
    created_at: Optional[datetime] = None
    metadata: Dict[str, Any] = {}
    matched_by: List[str] = []


class MemorySaveResponse(BaseModel):
    id: str
    classified_type: str
    extraction_queued: bool


class MemoryRecallResponse(BaseModel):
    results: List[MemoryResult]
    total: int
    modes_used: List[str]
    fusion: str = "rrf"


class MemoryReflectResponse(BaseModel):
    reflection: str
    based_on: List[MemoryResult] = []


class AgentContextResponse(BaseModel):
    agent_id: str
    representation: Optional[str] = None
    summary: Optional[str] = None
    recent_memories: List[MemoryResult] = []
    conclusions: List[str] = []
    entity_count: int = 0


class HealthResponse(BaseModel):
    healthy: bool
    version: str = "1.0.0"
    components: Dict[str, bool] = {}
    timestamp: datetime = Field(default_factory=datetime.utcnow)


# ── Browse / dashboard models ────────────────────────────────────────────────

class BrowseMemory(BaseModel):
    id: str
    content: str
    memory_type: str
    agent_name: Optional[str] = None
    importance: float
    access_count: int
    confirmed_count: int = 0
    contradicted_count: int = 0
    created_at: Optional[datetime] = None
    metadata: Dict[str, Any] = {}


class BrowseMemoriesResponse(BaseModel):
    memories: List[BrowseMemory]
    total: int
    limit: int
    offset: int


class AgentSummary(BaseModel):
    id: str
    name: str
    memory_count: int = 0
    entity_count: int = 0
    conclusion_count: int = 0
    representation: Optional[str] = None
    last_memory_at: Optional[datetime] = None
    has_summary: bool = False


class AgentsListResponse(BaseModel):
    agents: List[AgentSummary]


class TypeCount(BaseModel):
    memory_type: str
    count: int


class StatsResponse(BaseModel):
    total_memories: int = 0
    total_agents: int = 0
    total_entities: int = 0
    total_conclusions: int = 0
    by_type: List[TypeCount] = []
