import {
  definePlugin,
  runWorker,
  type PluginApiRequestInput,
  type PluginApiResponse,
  type PluginContext,
  type ToolResult,
  type ToolRunContext,
} from "@paperclipai/plugin-sdk";
import { API_ROUTES, DEFAULT_AGENT_PREFIX, DEFAULT_NEXUS_URL, TOOL_NAMES } from "./constants.js";
import {
  deriveAgentId,
  formatMemory,
  nexusHealth,
  nexusRecall,
  nexusReflect,
  nexusSave,
  normalizeNexusUrl,
  toPositiveInt,
  type NexusConfig,
  type RecallInput,
  type ReflectInput,
  type SaveInput,
} from "./nexus-client.js";

type PluginConfig = {
  nexusUrl?: string;
  nexusSecret?: string;
  nexusSecretRef?: string;
  agentIdPrefix?: string;
  defaultLimit?: number;
};

let currentContext: PluginContext | null = null;

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

async function resolveConfig(ctx: PluginContext): Promise<NexusConfig> {
  const raw = await ctx.config.get() as PluginConfig;
  let nexusSecret = typeof raw.nexusSecret === "string" ? raw.nexusSecret : process.env.NEXUS_SECRET ?? "";
  if (typeof raw.nexusSecretRef === "string" && raw.nexusSecretRef.trim()) {
    nexusSecret = await ctx.secrets.resolve(raw.nexusSecretRef.trim());
  }
  return {
    nexusUrl: normalizeNexusUrl(raw.nexusUrl ?? process.env.NEXUS_URL ?? DEFAULT_NEXUS_URL),
    nexusSecret,
    agentIdPrefix: typeof raw.agentIdPrefix === "string" && raw.agentIdPrefix.trim() ? raw.agentIdPrefix.trim() : DEFAULT_AGENT_PREFIX,
    defaultLimit: toPositiveInt(raw.defaultLimit, 8, 50),
  };
}

function toolError(error: unknown): ToolResult {
  return { error: error instanceof Error ? error.message : String(error) };
}

function withRunContext<T extends { agentId?: string; companyId?: string; projectId?: string; runId?: string }>(params: T, runCtx: ToolRunContext): T {
  return {
    ...params,
    companyId: params.companyId ?? runCtx.companyId,
    projectId: params.projectId ?? runCtx.projectId,
    runId: params.runId ?? runCtx.runId,
    agentId: params.agentId ?? runCtx.agentId,
  };
}

async function recordMetric(ctx: PluginContext, name: string, ok: boolean): Promise<void> {
  await ctx.metrics.write(`nexus.${name}`, 1, { status: ok ? "ok" : "error" });
}

async function handleRecall(ctx: PluginContext, params: unknown, runCtx: ToolRunContext): Promise<ToolResult> {
  const input = withRunContext(asRecord(params) as RecallInput, runCtx);
  if (typeof input.query !== "string" || !input.query.trim()) return { error: "query is required" };
  try {
    const config = await resolveConfig(ctx);
    const results = await nexusRecall(config, input);
    await recordMetric(ctx, "recall", true);
    return {
      content: results.length ? results.map(formatMemory).join("\n") : "No Nexus memories found.",
      data: { source: "nexus", agentId: deriveAgentId(config, input), count: results.length, results },
    };
  } catch (error) {
    await recordMetric(ctx, "recall", false);
    return toolError(error);
  }
}

async function handleSave(ctx: PluginContext, params: unknown, runCtx: ToolRunContext): Promise<ToolResult> {
  const input = withRunContext(asRecord(params) as SaveInput, runCtx);
  if (typeof input.content !== "string" || !input.content.trim()) return { error: "content is required" };
  try {
    const config = await resolveConfig(ctx);
    const response = await nexusSave(config, input);
    await recordMetric(ctx, "save", true);
    await ctx.activity.log({
      companyId: input.companyId ?? runCtx.companyId,
      message: "Saved Paperclip memory to Nexus",
      entityType: input.issueId ? "issue" : "agent",
      entityId: input.issueId ?? input.agentId ?? runCtx.agentId,
      metadata: { kind: input.kind, tags: input.tags, nexusAgentId: deriveAgentId(config, input) },
    });
    return { content: "Memory saved to Nexus.", data: { source: "nexus", saved: true, response } };
  } catch (error) {
    await recordMetric(ctx, "save", false);
    return toolError(error);
  }
}

async function handleReflect(ctx: PluginContext, params: unknown, runCtx: ToolRunContext): Promise<ToolResult> {
  const input = withRunContext(asRecord(params) as ReflectInput, runCtx);
  if (typeof input.query !== "string" || !input.query.trim()) return { error: "query is required" };
  try {
    const config = await resolveConfig(ctx);
    const reflection = await nexusReflect(config, input);
    await recordMetric(ctx, "reflect", true);
    return { content: reflection || "No Nexus reflection returned.", data: { source: "nexus", reflection } };
  } catch (error) {
    await recordMetric(ctx, "reflect", false);
    return toolError(error);
  }
}

async function handleStatus(ctx: PluginContext): Promise<ToolResult> {
  try {
    const config = await resolveConfig(ctx);
    const health = await nexusHealth(config);
    await recordMetric(ctx, "status", true);
    return {
      content: `Nexus reachable at ${config.nexusUrl}`,
      data: { source: "nexus", nexusUrl: config.nexusUrl, agentIdPrefix: config.agentIdPrefix, health },
    };
  } catch (error) {
    await recordMetric(ctx, "status", false);
    return toolError(error);
  }
}

function apiResponse(status: number, body: unknown): PluginApiResponse {
  return { status, body };
}

async function handleApiRequest(ctx: PluginContext, input: PluginApiRequestInput): Promise<PluginApiResponse> {
  try {
    const config = await resolveConfig(ctx);
    const body = asRecord(input.body);
    switch (input.routeKey) {
      case API_ROUTES.health:
        return apiResponse(200, { ok: true, nexusUrl: config.nexusUrl, health: await nexusHealth(config) });
      case API_ROUTES.recall:
        return apiResponse(200, { results: await nexusRecall(config, body as RecallInput) });
      case API_ROUTES.save:
        return apiResponse(200, { saved: true, response: await nexusSave(config, body as SaveInput) });
      case API_ROUTES.reflect:
        return apiResponse(200, { reflection: await nexusReflect(config, body as ReflectInput) });
      default:
        return apiResponse(404, { error: `Unknown Nexus route: ${input.routeKey}` });
    }
  } catch (error) {
    return apiResponse(502, { error: error instanceof Error ? error.message : String(error) });
  }
}

const plugin = definePlugin({
  async setup(ctx) {
    currentContext = ctx;
    ctx.tools.register(TOOL_NAMES.recall, {
      displayName: "Nexus Recall",
      description: "Search Nexus unified memory for relevant Paperclip context.",
      parametersSchema: { type: "object", properties: { query: { type: "string" } }, required: ["query"] },
    }, (params, runCtx) => handleRecall(ctx, params, runCtx));
    ctx.tools.register(TOOL_NAMES.save, {
      displayName: "Nexus Save",
      description: "Save durable Paperclip context to Nexus memory.",
      parametersSchema: { type: "object", properties: { content: { type: "string" } }, required: ["content"] },
    }, (params, runCtx) => handleSave(ctx, params, runCtx));
    ctx.tools.register(TOOL_NAMES.reflect, {
      displayName: "Nexus Reflect",
      description: "Synthesize relevant Nexus memory for planning or handoff.",
      parametersSchema: { type: "object", properties: { query: { type: "string" } }, required: ["query"] },
    }, (params, runCtx) => handleReflect(ctx, params, runCtx));
    ctx.tools.register(TOOL_NAMES.status, {
      displayName: "Nexus Status",
      description: "Check Nexus health from Paperclip.",
      parametersSchema: { type: "object", properties: {} },
    }, () => handleStatus(ctx));
    ctx.logger.info("Nexus Memory plugin ready");
  },
  async onHealth() {
    if (!currentContext) return { status: "error", message: "Plugin context not initialized" };
    const result = await handleStatus(currentContext);
    return result.error ? { status: "error", message: result.error } : { status: "ok", message: result.content, diagnostics: result.data };
  },
  async onValidateConfig(config) {
    const nexusUrl = normalizeNexusUrl(config.nexusUrl);
    try {
      new URL(nexusUrl);
      return { ok: true, warnings: [`Nexus URL configured: ${nexusUrl}`] };
    } catch {
      return { ok: false, errors: ["nexusUrl must be a valid URL"] };
    }
  },
  async onApiRequest(input) {
    if (!currentContext) return apiResponse(503, { error: "Plugin context not initialized" });
    return handleApiRequest(currentContext, input);
  },
});

export default plugin;
runWorker(plugin, import.meta.url);
