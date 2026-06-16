"""MCP (Model Context Protocol) server — all agents connect here."""

import asyncio
import json
import logging
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import StreamingResponse

log = logging.getLogger("nexus.mcp")

mcp_router = APIRouter()

TOOLS = [
    {
        "name": "memory_save",
        "description": "Save a memory. Auto-classifies type (world / experience / observation / preference), extracts entities, generates embeddings. Shared across all agents on the network.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "What to remember"},
                "agent_id": {"type": "string", "default": "default"},
                "importance": {"type": "number", "minimum": 0, "maximum": 1, "default": 0.5},
                "tags": {"type": "array", "items": {"type": "string"}},
                "metadata": {"type": "object"},
            },
            "required": ["content"],
        },
    },
    {
        "name": "memory_recall",
        "description": "Search all memories using 4-way parallel recall: semantic vector + lexical BM25 + entity graph + temporal recency. Results fused with Reciprocal Rank Fusion.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "agent_id": {"type": "string"},
                "limit": {"type": "integer", "default": 10},
                "memory_types": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Filter by type: world, experience, observation, preference",
                },
                "search_modes": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Modes to use: vector, lexical, graph, temporal",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "memory_reflect",
        "description": "LLM-driven deep synthesis over retrieved memories. Returns structured insights, patterns, and conclusions.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "agent_id": {"type": "string"},
                "context": {"type": "string"},
                "depth": {"type": "string", "enum": ["low", "mid", "high"], "default": "mid"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "agent_context",
        "description": "Get everything known about an agent: their LLM-generated representation, recent memories, extracted conclusions, and entity count.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "agent_id": {"type": "string"},
                "tokens": {"type": "integer", "default": 2000, "description": "Token budget for context"},
            },
            "required": ["agent_id"],
        },
    },
    {
        "name": "agent_learn",
        "description": "Teach an agent something new. Saves immediately with embedding + async LLM extraction.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "agent_id": {"type": "string"},
                "content": {"type": "string"},
                "importance": {"type": "number", "default": 0.5},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["agent_id", "content"],
        },
    },
    {
        "name": "nexus_status",
        "description": "Check health of Nexus and all components (postgres, redis, embeddings, LLM).",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "memory_save_lesson",
        "description": "WHEN TO USE: After making a mistake, receiving a correction, or learning something that prevents future errors. Saves a high-importance lesson memory (importance=0.9 auto-set, type=lesson). These are never decayed by consolidation and always loaded first in context.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "The lesson learned (e.g. 'I was wrong about X — the correct answer is Y because Z')"},
                "agent_id": {"type": "string", "default": "default"},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["content"],
        },
    },
    {
        "name": "memory_save_global",
        "description": "WHEN TO USE: To share important knowledge with ALL agents on all devices. Saves to the 'global' shared memory pool, visible to every agent during recall. Use for facts, patterns, or context that should be universally known.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "content": {"type": "string"},
                "memory_type": {"type": "string", "enum": ["world", "experience", "observation", "preference", "lesson"]},
                "importance": {"type": "number", "minimum": 0, "maximum": 1, "default": 0.6},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["content"],
        },
    },
    {
        "name": "memory_note_to_agent",
        "description": "WHEN TO USE: To leave a note or context for a specific other agent. Saves a memory attributed to that agent, so it appears in their context. Useful for agent-to-agent handoff or cross-agent knowledge transfer.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target_agent_id": {"type": "string", "description": "The agent to leave the note for"},
                "content": {"type": "string"},
                "importance": {"type": "number", "minimum": 0, "maximum": 1, "default": 0.65},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["target_agent_id", "content"],
        },
    },
    {
        "name": "memory_synthesize",
        "description": "WHEN TO USE: When you need a comprehensive understanding of a topic based on all stored memories. Uses LLM to synthesize all retrieved memories into a structured knowledge document. More thorough than recall.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "Topic to synthesize knowledge about"},
                "agent_id": {"type": "string", "description": "Limit to this agent's memories (optional)"},
                "limit": {"type": "integer", "default": 30, "description": "Max memories to draw from"},
            },
            "required": ["topic"],
        },
    },
    {
        "name": "agent_represent",
        "description": "WHEN TO USE: After significant new learning or at the start of a session after many memories have accumulated. Triggers an LLM rebuild of the agent's representation — a 3-5 sentence profile used in every context load.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "agent_id": {"type": "string"},
            },
            "required": ["agent_id"],
        },
    },
    {
        "name": "brainsync_search",
        "description": "WHEN TO USE: To search BrainSync project memory for architecture decisions, gotchas, conventions, and past fixes. Queries the local BrainSync knowledge base for the specified project.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query"},
                "project": {"type": "string", "default": "development1", "description": "BrainSync project name"},
                "limit": {"type": "integer", "default": 10, "minimum": 1, "maximum": 50},
                "mode": {"type": "string", "enum": ["semantic", "fulltext", "both"], "default": "semantic"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "brainsync_save",
        "description": "WHEN TO USE: To save an architectural decision, gotcha, convention, or fix to BrainSync project memory. These persist locally and sync back to Nexus.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Short title for the observation"},
                "content": {"type": "string", "description": "Full observation content"},
                "project": {"type": "string", "default": "development1"},
                "category": {
                    "type": "string",
                    "enum": ["how-it-works", "gotcha", "decision", "convention", "problem-fix", "what-changed", "discovery", "trade-off", "tool-pattern"],
                    "default": "how-it-works",
                },
            },
            "required": ["title", "content"],
        },
    },
    {
        "name": "brainsync_context",
        "description": "WHEN TO USE: At the start of a session to load full BrainSync project context including recent observations, active gotchas, and conventions.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "default": "development1"},
            },
            "required": [],
        },
    },
    {
        "name": "brainsync_gotchas",
        "description": "WHEN TO USE: Before starting work on a project to check for known traps, breaking changes, and critical warnings.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "default": "development1"},
            },
            "required": [],
        },
    },
    {
        "name": "brainsync_sync",
        "description": "WHEN TO USE: To pull all BrainSync observations for a project into Nexus memories so they are searchable via memory_recall across all agents.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "default": "development1"},
                "agent_id": {"type": "string", "default": "default"},
                "limit": {"type": "integer", "default": 100, "minimum": 1, "maximum": 500},
            },
            "required": [],
        },
    },
]


async def _dispatch(tool: str, args: dict, request: Request) -> str:
    import httpx
    base = str(request.base_url).rstrip("/")
    headers = {"Content-Type": "application/json"}
    if auth := request.headers.get("Authorization"):
        headers["Authorization"] = auth

    async with httpx.AsyncClient(timeout=30.0) as client:
        if tool == "memory_save":
            r = await client.post(f"{base}/v1/memory/save", json=args, headers=headers)
            r.raise_for_status()
            d = r.json()
            return f"Saved {d['id'][:8]}... | type: {d['classified_type']} | extraction queued: {d['extraction_queued']}"

        elif tool == "memory_recall":
            r = await client.post(f"{base}/v1/memory/recall", json=args, headers=headers)
            r.raise_for_status()
            d = r.json()
            if not d["results"]:
                return "No memories found."
            lines = [f"Found {d['total']} memories (modes: {', '.join(d['modes_used'])}):\n"]
            for i, m in enumerate(d["results"], 1):
                star = "★" if len(m["matched_by"]) > 1 else " "
                lines.append(f"{i}.{star}[{m['memory_type']}] score={m['score']:.3f}  {m['content'][:400]}")
            return "\n".join(lines)

        elif tool == "memory_reflect":
            r = await client.post(f"{base}/v1/memory/reflect", json=args, headers=headers)
            r.raise_for_status()
            return r.json()["reflection"]

        elif tool == "agent_context":
            agent_id = args.pop("agent_id")
            r = await client.get(f"{base}/v1/agents/{agent_id}/context", params=args, headers=headers)
            r.raise_for_status()
            d = r.json()
            lines = [f"Agent '{agent_id}':"]
            if d.get("representation"):
                lines.append(f"\n{d['representation']}")
            if d.get("conclusions"):
                lines.append(f"\nConclusions ({len(d['conclusions'])}):")
                for c in d["conclusions"][:5]:
                    lines.append(f"  - {c}")
            if d.get("recent_memories"):
                lines.append(f"\nMemories ({len(d['recent_memories'])}):")
                for m in d["recent_memories"][:5]:
                    lines.append(f"  - [{m['memory_type']}] {m['content'][:200]}")
            lines.append(f"\nKnown entities: {d.get('entity_count', 0)}")
            return "\n".join(lines)

        elif tool == "agent_learn":
            agent_id = args.pop("agent_id")
            r = await client.post(f"{base}/v1/agents/{agent_id}/learn", json=args, headers=headers)
            r.raise_for_status()
            d = r.json()
            return f"Learned for '{agent_id}': {d['id'][:8]}... | type: {d['classified_type']}"

        elif tool == "nexus_status":
            r = await client.get(f"{base}/health", headers=headers)
            r.raise_for_status()
            d = r.json()
            lines = [f"Nexus {'healthy' if d['healthy'] else 'DEGRADED'} v{d['version']}:"]
            for k, v in d.get("components", {}).items():
                lines.append(f"  {'✅' if v else '❌'} {k}")
            return "\n".join(lines)

        elif tool == "memory_save_lesson":
            payload = {
                "content": args.get("content", ""),
                "agent_id": args.get("agent_id", "default"),
                "memory_type": "lesson",
                "importance": 0.9,
                "tags": args.get("tags", []),
            }
            r = await client.post(f"{base}/v1/memory/save", json=payload, headers=headers)
            r.raise_for_status()
            d = r.json()
            return f"Lesson saved {d['id'][:8]}... | Will persist through consolidation | extraction queued: {d['extraction_queued']}"

        elif tool == "memory_save_global":
            payload = {
                "content": args.get("content", ""),
                "agent_id": "global",
                "memory_type": args.get("memory_type"),
                "importance": args.get("importance", 0.6),
                "tags": args.get("tags", []),
            }
            r = await client.post(f"{base}/v1/memory/save", json=payload, headers=headers)
            r.raise_for_status()
            d = r.json()
            return f"Global memory saved {d['id'][:8]}... | visible to all agents | type: {d['classified_type']}"

        elif tool == "memory_note_to_agent":
            target = args.get("target_agent_id", "")
            payload = {
                "content": args.get("content", ""),
                "agent_id": target,
                "memory_type": "observation",
                "importance": args.get("importance", 0.65),
                "tags": args.get("tags", []) + ["agent-note"],
            }
            r = await client.post(f"{base}/v1/memory/save", json=payload, headers=headers)
            r.raise_for_status()
            d = r.json()
            return f"Note saved for agent '{target}': {d['id'][:8]}..."

        elif tool == "memory_synthesize":
            topic = args.get("topic", "")
            params: dict = {"topic": topic, "limit": args.get("limit", 30)}
            if args.get("agent_id"):
                params["agent_id"] = args["agent_id"]
            r = await client.post(f"{base}/v1/memory/reflect", json={
                "query": topic,
                "agent_id": args.get("agent_id"),
                "depth": "high",
                "context": "Please synthesize all knowledge on this topic comprehensively.",
            }, headers=headers)
            r.raise_for_status()
            return r.json()["reflection"]

        elif tool == "brainsync_search":
            r = await client.post(f"{base}/v1/brainsync/search", json={
                "query": args.get("query", ""),
                "project": args.get("project", "development1"),
                "limit": args.get("limit", 10),
                "mode": args.get("mode", "semantic"),
            }, headers=headers)
            r.raise_for_status()
            d = r.json()
            if not d.get("results"):
                return "No BrainSync observations found."
            lines = [f"BrainSync: {d['total']} results for project '{d['project']}':\n"]
            for i, obs in enumerate(d["results"], 1):
                title = obs.get("title", "")
                content = obs.get("content", obs.get("text", ""))[:300]
                cat = obs.get("category", "")
                lines.append(f"{i}. [{cat}] {title}: {content}")
            return "\n".join(lines)

        elif tool == "brainsync_save":
            r = await client.post(f"{base}/v1/brainsync/save", json={
                "title": args.get("title", ""),
                "content": args.get("content", ""),
                "project": args.get("project", "development1"),
                "category": args.get("category", "how-it-works"),
            }, headers=headers)
            r.raise_for_status()
            return f"Saved to BrainSync project '{args.get('project', 'development1')}'"

        elif tool == "brainsync_context":
            project = args.get("project", "development1")
            r = await client.get(f"{base}/v1/brainsync/context/{project}", headers=headers)
            r.raise_for_status()
            d = r.json()
            lines = [f"BrainSync context for '{project}':"]
            for k, v in d.items():
                if isinstance(v, list):
                    lines.append(f"\n{k} ({len(v)}):")
                    for item in v[:5]:
                        t = item.get("title", "") if isinstance(item, dict) else str(item)
                        lines.append(f"  - {t}")
                elif v:
                    lines.append(f"\n{k}: {v}")
            return "\n".join(lines)

        elif tool == "brainsync_gotchas":
            project = args.get("project", "development1")
            r = await client.get(f"{base}/v1/brainsync/gotchas/{project}", headers=headers)
            r.raise_for_status()
            d = r.json()
            results = d.get("results", [])
            if not results:
                return f"No gotchas found for project '{project}'."
            lines = [f"BrainSync gotchas for '{project}' ({len(results)}):"]
            for obs in results:
                t = obs.get("title", "")
                c = obs.get("content", obs.get("text", ""))[:200]
                lines.append(f"  ⚠ {t}: {c}")
            return "\n".join(lines)

        elif tool == "brainsync_sync":
            r = await client.post(f"{base}/v1/brainsync/sync", json={
                "project": args.get("project", "development1"),
                "agent_id": args.get("agent_id", "default"),
                "limit": args.get("limit", 100),
            }, headers=headers)
            r.raise_for_status()
            d = r.json()
            return f"BrainSync sync complete: saved={d['saved']} skipped={d['skipped']} project='{d['project']}' agent='{d['agent_id']}'"

        elif tool == "agent_represent":
            agent_id = args.get("agent_id", "")
            r = await client.post(f"{base}/v1/browse/agents/{agent_id}/represent", headers=headers)
            r.raise_for_status()
            d = r.json()
            if d.get("rebuilt") and d.get("representation"):
                return f"Representation rebuilt for '{agent_id}':\n{d['representation']}"
            return f"No representation built for '{agent_id}' — not enough memories yet (need conclusions or experiences)."

        raise HTTPException(status_code=404, detail=f"Unknown tool: {tool}")


@mcp_router.get("/sse")
async def mcp_sse(request: Request):
    async def stream():
        # Required first event: tell the client where to POST tool calls
        yield "event: endpoint\ndata: /mcp\n\n"
        while True:
            await asyncio.sleep(15)
            yield ": keepalive\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    })


@mcp_router.post("")
@mcp_router.post("/")
async def mcp_post(request: Request):
    body = await request.json()
    method = body.get("method", "")
    msg_id = body.get("id")

    if method == "initialize":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
            "serverInfo": {"name": "nexus", "version": "1.0.0"},
        }}

    elif method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}

    elif method == "tools/call":
        params = body.get("params", {})
        try:
            result = await _dispatch(params.get("name", ""), params.get("arguments", {}), request)
            return {"jsonrpc": "2.0", "id": msg_id, "result": {"content": [{"type": "text", "text": result}]}}
        except Exception as e:
            log.error("Tool %s failed: %s", params.get("name"), e)
            return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32000, "message": str(e)}}

    elif method.startswith("notifications/"):
        # Notifications must not be responded to per MCP spec
        from fastapi.responses import Response
        return Response(status_code=204)

    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"Unknown: {method}"}}
