const PLUGIN_ID = "nexus-memory";
const DEFAULT_NEXUS_URL = "http://100.93.75.87:7777";
const DEFAULT_AGENT_ID = "openclaw";

function normalizeBaseUrl(value) {
  const raw = typeof value === "string" && value.trim() ? value.trim() : DEFAULT_NEXUS_URL;
  return raw.replace(/\/+$/, "");
}

function getEntryConfig(api, ctx) {
  return (
    ctx?.config?.plugins?.entries?.[PLUGIN_ID]?.config ??
    api?.config?.plugins?.entries?.[PLUGIN_ID]?.config ??
    {}
  );
}

function resolveConfig(api, ctx) {
  const entry = getEntryConfig(api, ctx);
  return {
    nexusUrl: normalizeBaseUrl(entry.nexusUrl ?? process.env.NEXUS_URL),
    nexusSecret: String(entry.nexusSecret ?? process.env.NEXUS_SECRET ?? ""),
    agentId: String(entry.agentId ?? process.env.NEXUS_AGENT_ID ?? DEFAULT_AGENT_ID),
    autoRecall: entry.autoRecall !== false,
  };
}

function headers(config, hasBody = false) {
  const result = {};
  if (hasBody) result["content-type"] = "application/json";
  if (config.nexusSecret) result.authorization = `Bearer ${config.nexusSecret}`;
  return result;
}

async function nexusFetchJson(config, path, options = {}) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), options.timeoutMs ?? 8000);
  try {
    const response = await fetch(`${config.nexusUrl}${path}`, {
      method: options.method ?? "GET",
      headers: headers(config, options.body !== undefined),
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: controller.signal,
    });

    const text = await response.text();
    let data = null;
    if (text.trim()) {
      try {
        data = JSON.parse(text);
      } catch {
        data = { text };
      }
    }

    if (!response.ok) {
      const message = data?.detail ?? data?.error ?? data?.message ?? response.statusText;
      throw new Error(`Nexus ${response.status}: ${message}`);
    }

    return data;
  } finally {
    clearTimeout(timeout);
  }
}

async function recall(config, params) {
  const data = await nexusFetchJson(config, "/v1/memory/recall", {
    method: "POST",
    timeoutMs: 12000,
    body: {
      query: String(params.query ?? "").slice(0, 1000),
      agent_id: params.agentId ?? config.agentId,
      limit: Number.isFinite(params.limit) ? Math.max(1, Math.min(25, Math.floor(params.limit))) : 8,
      memory_types: Array.isArray(params.memoryTypes) ? params.memoryTypes : [],
      search_modes: Array.isArray(params.searchModes) && params.searchModes.length
        ? params.searchModes
        : ["vector", "lexical", "graph", "temporal"],
    },
  });
  return Array.isArray(data?.results) ? data.results : [];
}

async function saveMemory(config, params) {
  return await nexusFetchJson(config, "/v1/memory/save", {
    method: "POST",
    timeoutMs: 10000,
    body: {
      content: String(params.content ?? "").slice(0, 8000),
      agent_id: params.agentId ?? config.agentId,
      memory_type: params.type ?? params.memoryType ?? "observation",
      importance: Number.isFinite(params.importance) ? params.importance : 0.6,
      tags: Array.isArray(params.tags) ? params.tags : [],
    },
  });
}


function toolJson(value) {
  const text = typeof value?.text === "string" ? value.text : JSON.stringify(value, null, 2);
  return {
    type: "json",
    value,
    text,
  };
}

function formatMemory(memory) {
  const type = memory.memory_type ?? memory.type ?? "memory";
  const score = Number.isFinite(memory.score) ? ` score=${memory.score.toFixed(2)}` : "";
  const content = String(memory.content ?? "").replace(/\s+/g, " ").trim();
  return `[${type}${score}] ${content}`.trim();
}

function createRecallTool(api) {
  return {
    name: "memory_recall",
    label: "Nexus Memory Recall",
    description: "Search Nexus long-term memory using vector, lexical, graph, and temporal recall. Use this before answering questions about prior work, preferences, decisions, lessons, people, or project context.",
    promptSnippet: "memory_recall: search Nexus long-term memory before answering questions about prior work, preferences, decisions, lessons, people, or project context.",
    parameters: {
      type: "object",
      properties: {
        query: { type: "string" },
        limit: { type: "integer", minimum: 1, maximum: 25 },
        agentId: { type: "string" },
        memoryTypes: { type: "array", items: { type: "string" } },
        searchModes: { type: "array", items: { type: "string", enum: ["vector", "lexical", "graph", "temporal"] } }
      },
      required: ["query"],
      additionalProperties: false
    },
    async execute(_toolCallId, params, _signal, _onUpdate, ctx) {
      const config = resolveConfig(api, ctx);
      const results = await recall(config, params);
      return toolJson({
        source: "nexus",
        count: results.length,
        agentId: params.agentId ?? config.agentId,
        results,
        text: results.length ? results.map(formatMemory).join("\n") : "No Nexus memories found."
      });
    }
  };
}

function createStoreTool(api) {
  return {
    name: "memory_store",
    label: "Nexus Memory Store",
    description: "Save a durable memory, lesson, user preference, project fact, or important observation to Nexus long-term memory.",
    promptSnippet: "memory_store: save durable lessons, preferences, project facts, and important observations to Nexus long-term memory.",
    parameters: {
      type: "object",
      properties: {
        content: { type: "string" },
        type: { type: "string" },
        importance: { type: "number", minimum: 0, maximum: 1 },
        tags: { type: "array", items: { type: "string" } },
        agentId: { type: "string" }
      },
      required: ["content"],
      additionalProperties: false
    },
    async execute(_toolCallId, params, _signal, _onUpdate, ctx) {
      const config = resolveConfig(api, ctx);
      const saved = await saveMemory(config, params);
      return toolJson({ source: "nexus", saved: true, response: saved, text: "Memory saved to Nexus." });
    }
  };
}

function createForgetTool(api) {
  return {
    name: "memory_forget",
    label: "Nexus Memory Forget",
    description: "Nexus does not currently support safe forget-by-query from OpenClaw. Returns dashboard guidance for manual deletion.",
    parameters: {
      type: "object",
      properties: { query: { type: "string" } },
      required: ["query"],
      additionalProperties: false
    },
    async execute(_toolCallId, params, _signal, _onUpdate, ctx) {
      const config = resolveConfig(api, ctx);
      return toolJson({
        source: "nexus",
        query: params.query,
        text: `Nexus forget-by-query is not exposed through this plugin. Open ${config.nexusUrl}/ to review and delete specific memories.`
      });
    }
  };
}

function buildPromptSection({ availableTools }) {
  if (!availableTools?.has?.("memory_recall")) return [];
  return [
    "## Nexus Memory Recall",
    "Before answering questions involving prior work, decisions, dates, people, preferences, lessons, todos, project context, or anything the user may expect you to remember: call memory_recall with a concise query. Use memory_store for durable lessons, preferences, and important project facts that should be remembered by future sessions.",
    ""
  ];
}

const plugin = {
  id: PLUGIN_ID,
  name: "Nexus Memory",
  description: "Unified long-term memory via Nexus.",
  kind: "memory",
  register(api) {
    api.registerMemoryCapability?.({ promptBuilder: buildPromptSection });
    api.registerTool(createRecallTool(api));
    api.registerTool(createStoreTool(api));
    api.registerTool(createForgetTool(api));
    api.logger?.info?.("[nexus-memory] Plugin registered");
  }
};

export default plugin;
