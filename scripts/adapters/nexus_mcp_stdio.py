#!/usr/bin/env python3
"""Nexus stdio MCP bridge for clients that cannot use HTTP MCP directly."""
import json
import os
import sys
import urllib.error
import urllib.request

NEXUS_URL = os.environ.get("NEXUS_URL", "http://100.93.75.87:7777").rstrip("/")
NEXUS_SECRET = os.environ.get("NEXUS_SECRET", "")
DEFAULT_AGENT_ID = os.environ.get("NEXUS_AGENT_ID", "stdio-agent")
DEVICE = os.environ.get("NEXUS_DEVICE") or os.environ.get("HOSTNAME") or os.uname().nodename
SOURCE = os.environ.get("NEXUS_SOURCE", DEFAULT_AGENT_ID.split(":", 1)[0])

TOOLS = [
    {"name":"memory_save","description":"Save durable memory to Nexus.","inputSchema":{"type":"object","properties":{"content":{"type":"string"},"agent_id":{"type":"string"},"memory_type":{"type":"string"},"importance":{"type":"number","default":0.5},"tags":{"type":"array","items":{"type":"string"}},"metadata":{"type":"object"}},"required":["content"]}},
    {"name":"memory_recall","description":"Recall relevant Nexus memories.","inputSchema":{"type":"object","properties":{"query":{"type":"string"},"agent_id":{"type":"string"},"limit":{"type":"integer","default":10},"memory_types":{"type":"array","items":{"type":"string"}},"search_modes":{"type":"array","items":{"type":"string"}}},"required":["query"]}},
    {"name":"memory_reflect","description":"Synthesize memories into a reflection.","inputSchema":{"type":"object","properties":{"query":{"type":"string"},"agent_id":{"type":"string"},"depth":{"type":"string","default":"mid"},"context":{"type":"string"}},"required":["query"]}},
    {"name":"agent_context","description":"Get token-budgeted context for an agent.","inputSchema":{"type":"object","properties":{"agent_id":{"type":"string"},"tokens":{"type":"integer","default":2000}},"required":["agent_id"]}},
    {"name":"nexus_status","description":"Check Nexus health.","inputSchema":{"type":"object","properties":{}}},
    {"name":"memory_save_lesson","description":"Save a high-importance lesson.","inputSchema":{"type":"object","properties":{"content":{"type":"string"},"agent_id":{"type":"string"},"tags":{"type":"array","items":{"type":"string"}}},"required":["content"]}},
    {"name":"memory_save_global","description":"Save shared global memory visible to all agents.","inputSchema":{"type":"object","properties":{"content":{"type":"string"},"memory_type":{"type":"string"},"importance":{"type":"number","default":0.6},"tags":{"type":"array","items":{"type":"string"}}},"required":["content"]}},
]

def request(method, path, body=None):
    headers = {"Content-Type": "application/json"}
    if NEXUS_SECRET:
        headers["Authorization"] = f"Bearer {NEXUS_SECRET}"
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(f"{NEXUS_URL}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        raise RuntimeError(f"Nexus HTTP {e.code}: {detail}")

def enrich(args):
    args = dict(args or {})
    args.setdefault("agent_id", DEFAULT_AGENT_ID)
    metadata = dict(args.get("metadata") or {})
    metadata.setdefault("device", DEVICE)
    metadata.setdefault("hostname", DEVICE)
    metadata.setdefault("source", SOURCE)
    args["metadata"] = metadata
    return args

def text_result(text):
    return {"content": [{"type": "text", "text": text}]}

def call_tool(name, args):
    args = enrich(args)
    if name == "nexus_status":
        return text_result(json.dumps(request("GET", "/health"), indent=2))
    if name == "memory_save_lesson":
        args["memory_type"] = "lesson"; args["importance"] = 0.9
        d = request("POST", "/v1/memory/save", args)
        return text_result(f"Lesson saved: {d['id']} type={d['classified_type']} deduplicated={d.get('deduplicated', False)}")
    if name == "memory_save_global":
        args["agent_id"] = "global"
        d = request("POST", "/v1/memory/save", args)
        return text_result(f"Global memory saved: {d['id']} type={d['classified_type']}")
    if name == "memory_save":
        d = request("POST", "/v1/memory/save", args)
        return text_result(f"Memory saved: {d['id']} type={d['classified_type']} queued={d['extraction_queued']} deduplicated={d.get('deduplicated', False)}")
    if name == "memory_recall":
        d = request("POST", "/v1/memory/recall", args)
        lines = [f"Found {d['total']} memories via {', '.join(d['modes_used'])}:"]
        for i, m in enumerate(d.get("results", []), 1):
            lines.append(f"{i}. [{m.get('memory_type')}] score={m.get('score',0):.3f} {m.get('content','')}")
        return text_result("\n".join(lines))
    if name == "memory_reflect":
        return text_result(request("POST", "/v1/memory/reflect", args).get("reflection", ""))
    if name == "agent_context":
        agent_id = args.pop("agent_id", DEFAULT_AGENT_ID)
        tokens = args.pop("tokens", 2000)
        return text_result(json.dumps(request("GET", f"/v1/agents/{agent_id}/context?tokens={tokens}"), indent=2))
    raise RuntimeError(f"Unknown tool: {name}")

def respond(msg, result=None, error=None):
    out = {"jsonrpc":"2.0", "id": msg.get("id")}
    if error:
        out["error"] = {"code": -32000, "message": str(error)}
    else:
        out["result"] = result
    print(json.dumps(out), flush=True)

for line in sys.stdin:
    if not line.strip():
        continue
    msg = json.loads(line)
    method = msg.get("method")
    try:
        if method == "initialize":
            respond(msg, {"protocolVersion":"2024-11-05", "capabilities":{"tools":{}}, "serverInfo":{"name":"nexus-memory", "version":"1.0.0"}})
        elif method == "tools/list":
            respond(msg, {"tools": TOOLS})
        elif method == "tools/call":
            params = msg.get("params", {})
            respond(msg, call_tool(params.get("name"), params.get("arguments", {})))
        elif method == "notifications/initialized":
            continue
        else:
            respond(msg, error=f"Unknown method: {method}")
    except Exception as e:
        respond(msg, error=e)
