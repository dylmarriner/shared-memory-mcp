"""
Nexus — Unified Agent Memory Server
Tailscale: http://100.93.75.87:7777
MCP: http://100.93.75.87:7777/mcp
Dashboard: http://100.93.75.87:7777/
"""

import asyncio
import logging
from contextlib import asynccontextmanager

import redis.asyncio as aioredis
from fastapi import FastAPI, Depends, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from sqlalchemy import text

from app.config import settings
from app.db import engine, SessionLocal
from app.models.schema import Base
from app.routers.memory import router as memory_router
from app.routers.agents import router as agents_router
from app.routers.search import router as search_router
from app.routers.admin import router as admin_router
from app.routers.browse import router as browse_router
from app.routers.stream import router as stream_router
from app.mcp import mcp_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("nexus")


async def _run_migrations():
    """Apply schema upgrades safely using IF NOT EXISTS / ADD COLUMN IF NOT EXISTS."""
    async with engine.begin() as conn:
        # Base tables via ORM
        await conn.run_sync(Base.metadata.create_all)

        # Add new columns to memories if upgrading from an older schema
        for col_sql in [
            "ALTER TABLE memories ADD COLUMN IF NOT EXISTS confirmed_count INT NOT NULL DEFAULT 0",
            "ALTER TABLE memories ADD COLUMN IF NOT EXISTS contradicted_count INT NOT NULL DEFAULT 0",
        ]:
            try:
                await conn.execute(text(col_sql))
            except Exception:
                pass

        # Summaries table (in case ORM didn't create it yet)
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS summaries (
                id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                agent_id    UUID NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
                content     TEXT NOT NULL,
                memory_count INT NOT NULL DEFAULT 0,
                created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """))
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS idx_summaries_agent ON summaries(agent_id)"
        ))


async def _ensure_global_agent():
    """Ensure the 'global' shared pool agent exists."""
    async with SessionLocal() as db:
        try:
            await db.execute(text("""
                INSERT INTO agents (name, metadata)
                VALUES ('global', '{"system": true, "description": "Shared global memory pool"}')
                ON CONFLICT (name) DO NOTHING
            """))
            await db.commit()
        except Exception as e:
            log.warning("Global agent ensure failed: %s", e)


async def _learning_loop(redis_client: aioredis.Redis, interval: int):
    while True:
        await asyncio.sleep(interval)
        try:
            await redis_client.rpush("nexus:consolidate", "1")
        except Exception:
            pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("Nexus starting — port %d", settings.nexus_port)

    await _run_migrations()
    await _ensure_global_agent()

    redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)
    app.state.redis = redis_client
    app.state.settings = settings

    task = asyncio.create_task(
        _learning_loop(redis_client, settings.learning_interval)
    )

    log.info("Nexus ready — REST: /v1  MCP: /mcp  Dashboard: /")
    yield

    task.cancel()
    await redis_client.aclose()
    await engine.dispose()
    log.info("Nexus stopped")


app = FastAPI(
    title="Nexus",
    description="Unified agent memory — semantic · lexical · graph · temporal recall.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _verify_key(request: Request):
    secret = settings.nexus_secret
    if not secret or secret == "change-me":
        return
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing Bearer token")
    if auth.removeprefix("Bearer ").strip() != secret:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")


app.include_router(memory_router,  prefix="/v1/memory",  tags=["memory"],  dependencies=[Depends(_verify_key)])
app.include_router(agents_router,  prefix="/v1/agents",  tags=["agents"],  dependencies=[Depends(_verify_key)])
app.include_router(search_router,  prefix="/v1/search",  tags=["search"],  dependencies=[Depends(_verify_key)])
app.include_router(admin_router,   prefix="/v1",         tags=["admin"],   dependencies=[Depends(_verify_key)])
app.include_router(browse_router,  prefix="/v1/browse",  tags=["browse"],  dependencies=[Depends(_verify_key)])
app.include_router(stream_router,  prefix="/v1",         tags=["stream"])  # auth handled internally (EventSource can't set headers)
app.include_router(mcp_router,     prefix="/mcp",        tags=["mcp"])


@app.get("/health")
async def health(request: Request):
    from app.routers.admin import health as _h
    async with SessionLocal() as db:
        return await _h(request, db)


_DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Nexus Memory Browser</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:system-ui,-apple-system,sans-serif;background:#080810;color:#c8c8d8;min-height:100vh;display:flex;flex-direction:column}
header{background:linear-gradient(135deg,#1a0a2e,#0d1117);border-bottom:1px solid #2a1f45;padding:.75rem 1.5rem;display:flex;align-items:center;gap:1rem;flex-shrink:0}
header h1{color:#a78bfa;font-size:1.2rem;font-weight:700;letter-spacing:-.01em}
header .sub{color:#555;font-size:.8rem;flex:1}
.live-badge{background:#1a1a2e;border:1px solid #3b2f6b;border-radius:20px;padding:.25rem .75rem;font-size:.75rem;color:#7c6fa8;display:flex;align-items:center;gap:.4rem}
.live-dot{width:6px;height:6px;border-radius:50%;background:#22c55e;animation:pulse 2s infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.3}}
.stats-bar{background:#0e0e1a;border-bottom:1px solid #1e1e2e;padding:.6rem 1.5rem;display:flex;flex-wrap:wrap;gap:1.5rem;align-items:center;flex-shrink:0}
.stat{display:flex;flex-direction:column;align-items:center}
.stat .val{font-size:1.4rem;font-weight:700;color:#a78bfa;line-height:1}
.stat .lbl{font-size:.7rem;color:#555;text-transform:uppercase;letter-spacing:.05em}
.type-pills{display:flex;flex-wrap:wrap;gap:.4rem;flex:1}
.pill{background:#1a1527;border:1px solid #2d2345;border-radius:12px;padding:.2rem .6rem;font-size:.72rem;color:#9580c8;cursor:pointer;transition:all .15s}
.pill:hover,.pill.active{background:#2d1f50;border-color:#7c3aed;color:#c4b5fd}
.layout{display:flex;flex:1;overflow:hidden}
.sidebar{width:200px;border-right:1px solid #1e1e2e;display:flex;flex-direction:column;flex-shrink:0;overflow-y:auto;background:#0a0a14}
.sidebar h2{font-size:.7rem;color:#444;text-transform:uppercase;letter-spacing:.08em;padding:.75rem 1rem .4rem}
.agent-item{padding:.5rem 1rem;cursor:pointer;display:flex;justify-content:space-between;align-items:center;border-left:2px solid transparent;transition:all .15s;font-size:.82rem}
.agent-item:hover{background:#11112a;border-left-color:#4c3a7c}
.agent-item.active{background:#150e2a;border-left-color:#7c3aed;color:#c4b5fd}
.agent-count{background:#1a1527;border-radius:10px;padding:.1rem .45rem;font-size:.7rem;color:#666}
.main{flex:1;display:flex;flex-direction:column;overflow:hidden}
.search-bar{padding:.75rem 1.25rem;background:#0a0a14;border-bottom:1px solid #1a1a2e;display:flex;gap:.6rem;align-items:center;flex-shrink:0}
.search-bar input{flex:1;background:#111120;border:1px solid #2a2a3e;border-radius:6px;padding:.45rem .75rem;color:#c8c8d8;font-size:.85rem;outline:none;transition:border-color .15s}
.search-bar input:focus{border-color:#7c3aed}
.search-bar select{background:#111120;border:1px solid #2a2a3e;border-radius:6px;padding:.45rem .6rem;color:#c8c8d8;font-size:.82rem;outline:none;cursor:pointer}
.memories{flex:1;overflow-y:auto;padding:.75rem 1.25rem;display:flex;flex-direction:column;gap:.5rem}
.mem-card{background:#0f0f1e;border:1px solid #1e1e30;border-radius:8px;padding:.85rem 1rem;transition:border-color .15s;position:relative}
.mem-card:hover{border-color:#2d1f50}
.mem-header{display:flex;align-items:center;gap:.5rem;margin-bottom:.45rem;flex-wrap:wrap}
.type-badge{border-radius:4px;padding:.15rem .5rem;font-size:.7rem;font-weight:600;text-transform:uppercase;letter-spacing:.04em}
.badge-world{background:#1a2a1a;color:#86efac;border:1px solid #1a3a1a}
.badge-experience{background:#1a1a2a;color:#93c5fd;border:1px solid #1a1a3a}
.badge-observation{background:#2a1a2a;color:#d8b4fe;border:1px solid #3a1a3a}
.badge-preference{background:#2a1a10;color:#fdba74;border:1px solid #3a1a10}
.badge-lesson{background:#2a0a0a;color:#f87171;border:1px solid #3a0a0a}
.badge-other{background:#1a1a1a;color:#9ca3af;border:1px solid #2a2a2a}
.mem-agent{font-size:.72rem;color:#666;flex:1}
.mem-date{font-size:.7rem;color:#444}
.mem-content{font-size:.83rem;line-height:1.55;color:#c0c0d0;word-break:break-word}
.mem-footer{display:flex;gap:1rem;margin-top:.5rem;align-items:center}
.mem-meta{font-size:.7rem;color:#444;flex:1}
.imp-bar{display:inline-block;width:50px;height:4px;background:#1a1a2a;border-radius:2px;vertical-align:middle;margin-left:.3rem;overflow:hidden}
.imp-fill{height:100%;background:#7c3aed;border-radius:2px}
.del-btn{background:transparent;border:1px solid #2a1a1a;color:#5a2020;border-radius:4px;padding:.15rem .5rem;font-size:.7rem;cursor:pointer;transition:all .15s}
.del-btn:hover{background:#2a0a0a;color:#f87171;border-color:#5a1a1a}
.pagination{padding:.6rem 1.25rem;background:#0a0a14;border-top:1px solid #1a1a2e;display:flex;align-items:center;gap:.75rem;justify-content:center;flex-shrink:0}
.page-btn{background:#111120;border:1px solid #2a2a3e;border-radius:5px;padding:.3rem .8rem;color:#8878b8;font-size:.8rem;cursor:pointer;transition:all .15s}
.page-btn:hover:not(:disabled){background:#1e1a30;border-color:#5a3a8a;color:#c4b5fd}
.page-btn:disabled{opacity:.3;cursor:default}
.page-info{font-size:.78rem;color:#555}
.ticker{background:#060610;border-top:1px solid #1a1527;padding:.4rem 1.5rem;font-size:.75rem;color:#554d7a;display:flex;align-items:center;gap:.5rem;min-height:28px;flex-shrink:0;overflow:hidden}
.ticker-event{animation:fadeSlide .4s ease}
@keyframes fadeSlide{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:translateY(0)}}
.empty{text-align:center;color:#333;padding:2rem;font-size:.85rem}
.loading{text-align:center;color:#444;padding:1.5rem;font-size:.8rem}
::-webkit-scrollbar{width:5px}
::-webkit-scrollbar-track{background:#080810}
::-webkit-scrollbar-thumb{background:#2a2040;border-radius:3px}
::-webkit-scrollbar-thumb:hover{background:#3d3060}
</style>
</head>
<body>
<header>
  <h1>&#129504; Nexus</h1>
  <span class="sub">Unified agent memory &middot; semantic &middot; lexical &middot; graph &middot; temporal</span>
  <div class="live-badge"><span class="live-dot"></span><span id="live-count">0 new</span></div>
</header>

<div class="stats-bar">
  <div class="stat"><span class="val" id="s-memories">&#8230;</span><span class="lbl">Memories</span></div>
  <div class="stat"><span class="val" id="s-agents">&#8230;</span><span class="lbl">Agents</span></div>
  <div class="stat"><span class="val" id="s-entities">&#8230;</span><span class="lbl">Entities</span></div>
  <div class="stat"><span class="val" id="s-conclusions">&#8230;</span><span class="lbl">Conclusions</span></div>
  <div class="type-pills" id="type-pills"></div>
</div>

<div class="layout">
  <nav class="sidebar">
    <h2>Agents</h2>
    <div id="agent-list"></div>
  </nav>

  <div class="main">
    <div class="search-bar">
      <input type="text" id="search-input" placeholder="Search memories&#8230;" />
      <select id="type-filter">
        <option value="">All types</option>
        <option value="world">World</option>
        <option value="experience">Experience</option>
        <option value="observation">Observation</option>
        <option value="preference">Preference</option>
        <option value="lesson">Lesson</option>
      </select>
    </div>
    <div class="memories" id="memories"></div>
    <div class="pagination" id="pagination" style="display:none">
      <button class="page-btn" id="prev-btn" onclick="changePage(-1)" disabled>&#8592; Prev</button>
      <span class="page-info" id="page-info"></span>
      <button class="page-btn" id="next-btn" onclick="changePage(1)">Next &#8594;</button>
    </div>
  </div>
</div>

<div class="ticker" id="ticker">&#9889; Connecting to live feed&#8230;</div>

<script>
const TOKEN = "__NEXUS_TOKEN__";
const LIMIT = 20;

let state = {
  agent: null,
  type: "",
  query: "",
  offset: 0,
  total: 0,
  liveCount: 0,
};

function apiFetch(path, opts = {}) {
  return fetch(path, {
    ...opts,
    headers: { Authorization: "Bearer " + TOKEN, "Content-Type": "application/json", ...(opts.headers || {}) }
  }).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); });
}

function typeBadgeClass(t) {
  const m = { world: "badge-world", experience: "badge-experience", observation: "badge-observation", preference: "badge-preference", lesson: "badge-lesson" };
  return m[t] || "badge-other";
}

function fmtDate(dt) {
  if (!dt) return "";
  const d = new Date(dt);
  return d.toLocaleDateString() + " " + d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function renderMemory(m) {
  const imp = Math.round(m.importance * 100);
  return `<div class="mem-card" id="mc-${m.id}">
    <div class="mem-header">
      <span class="type-badge ${typeBadgeClass(m.memory_type)}">${m.memory_type}</span>
      <span class="mem-agent">${m.agent_name || "?"}</span>
      <span class="mem-date">${fmtDate(m.created_at)}</span>
    </div>
    <div class="mem-content">${escHtml(m.content)}</div>
    <div class="mem-footer">
      <span class="mem-meta">
        importance: ${imp}%<span class="imp-bar"><span class="imp-fill" style="width:${imp}%"></span></span>
        &nbsp;accessed: ${m.access_count}x
        ${m.confirmed_count ? " &nbsp;&#10003; " + m.confirmed_count : ""}
        ${m.contradicted_count ? " &nbsp;&#9888; " + m.contradicted_count : ""}
      </span>
      <button class="del-btn" onclick="deleteMemory('${m.id}')">Delete</button>
    </div>
  </div>`;
}

function escHtml(s) {
  return s.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
}

async function loadMemories() {
  const container = document.getElementById("memories");
  container.innerHTML = '<div class="loading">Loading&#8230;</div>';
  const params = new URLSearchParams({ limit: LIMIT, offset: state.offset });
  if (state.query) params.set("q", state.query);
  if (state.agent) params.set("agent", state.agent);
  if (state.type) params.set("type", state.type);
  try {
    const data = await apiFetch("/v1/browse/memories?" + params);
    state.total = data.total;
    if (!data.memories.length) {
      container.innerHTML = '<div class="empty">No memories found.</div>';
      document.getElementById("pagination").style.display = "none";
      return;
    }
    container.innerHTML = data.memories.map(renderMemory).join("");
    updatePagination();
  } catch(e) {
    container.innerHTML = '<div class="empty">Error loading memories.</div>';
  }
}

function updatePagination() {
  const pages = Math.ceil(state.total / LIMIT);
  const current = Math.floor(state.offset / LIMIT) + 1;
  const pag = document.getElementById("pagination");
  if (pages <= 1) { pag.style.display = "none"; return; }
  pag.style.display = "flex";
  document.getElementById("page-info").textContent = `Page ${current} of ${pages} (${state.total} total)`;
  document.getElementById("prev-btn").disabled = state.offset === 0;
  document.getElementById("next-btn").disabled = state.offset + LIMIT >= state.total;
}

function changePage(dir) {
  state.offset = Math.max(0, state.offset + dir * LIMIT);
  loadMemories();
}

async function loadStats() {
  try {
    const data = await apiFetch("/v1/browse/stats");
    document.getElementById("s-memories").textContent = data.total_memories;
    document.getElementById("s-agents").textContent = data.total_agents;
    document.getElementById("s-entities").textContent = data.total_entities;
    document.getElementById("s-conclusions").textContent = data.total_conclusions;
    const pills = document.getElementById("type-pills");
    pills.innerHTML = (data.by_type || []).map(t =>
      `<span class="pill${state.type === t.memory_type ? " active" : ""}" onclick="filterType('${t.memory_type}')">${t.memory_type} <b>${t.count}</b></span>`
    ).join("");
  } catch(e) {}
}

async function loadAgents() {
  try {
    const data = await apiFetch("/v1/browse/agents");
    const list = document.getElementById("agent-list");
    const allItem = `<div class="agent-item${!state.agent ? " active" : ""}" onclick="filterAgent(null)">
      <span>All agents</span>
    </div>`;
    const items = (data.agents || []).map(a =>
      `<div class="agent-item${state.agent === a.name ? " active" : ""}" onclick="filterAgent('${escHtml(a.name)}')">
        <span title="${a.name}">${a.name.length > 12 ? a.name.slice(0,12)+"…" : a.name}</span>
        <span class="agent-count">${a.memory_count}</span>
      </div>`
    ).join("");
    list.innerHTML = allItem + items;
  } catch(e) {}
}

function filterAgent(name) {
  state.agent = name;
  state.offset = 0;
  loadAll();
}

function filterType(type) {
  state.type = state.type === type ? "" : type;
  document.getElementById("type-filter").value = state.type;
  state.offset = 0;
  loadAll();
}

async function deleteMemory(id) {
  if (!confirm("Delete this memory?")) return;
  try {
    await apiFetch("/v1/browse/memories/" + id, { method: "DELETE" });
    document.getElementById("mc-" + id)?.remove();
    loadStats();
  } catch(e) {
    alert("Delete failed: " + e.message);
  }
}

function loadAll() {
  loadStats();
  loadAgents();
  loadMemories();
}

// Search debounce
let searchTimer;
document.getElementById("search-input").addEventListener("input", e => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    state.query = e.target.value.trim();
    state.offset = 0;
    loadMemories();
  }, 350);
});

document.getElementById("type-filter").addEventListener("change", e => {
  state.type = e.target.value;
  state.offset = 0;
  loadAll();
});

// SSE live feed
function connectSSE() {
  const ticker = document.getElementById("ticker");
  const es = new EventSource("/v1/stream?" + new URLSearchParams({ Authorization: "Bearer " + TOKEN }));

  es.addEventListener("connected", () => {
    ticker.innerHTML = "&#9889; Live feed connected";
  });

  es.addEventListener("memory", e => {
    const data = JSON.parse(e.data);
    state.liveCount++;
    document.getElementById("live-count").textContent = state.liveCount + " new";
    ticker.innerHTML = `<span class="ticker-event">&#9889; [${data.memory_type}] <b>${escHtml((data.agent_name||"?")}:</b> ${escHtml((data.content||"").slice(0,120))}</span>`;
    if (state.offset === 0 && !state.query && !state.type && !state.agent) {
      loadMemories();
    }
    loadStats();
  });

  es.onerror = () => {
    ticker.innerHTML = "&#9889; Live feed disconnected — reconnecting&#8230;";
    es.close();
    setTimeout(connectSSE, 5000);
  };
}

// Initial load
loadAll();
connectSSE();

// Periodic refresh
setInterval(loadAll, 30000);
</script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def dashboard():
    token = settings.nexus_secret or ""
    html = _DASHBOARD_HTML.replace("__NEXUS_TOKEN__", token)
    return HTMLResponse(content=html)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.nexus_port, reload=False)
