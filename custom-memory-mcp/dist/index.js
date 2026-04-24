import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { SSEServerTransport } from "@modelcontextprotocol/sdk/server/sse.js";
import { CallToolRequestSchema, ListToolsRequestSchema, } from "@modelcontextprotocol/sdk/types.js";
import express from "express";
import cors from "cors";
import path from "node:path";
import { initDatabase } from "./database.js";
import { ForgetMemorySchema, SearchMemorySchema, UpsertMemorySchema, UpdateMemorySchema, } from "./schemas.js";
const PORT = Number(process.env.PORT ?? 3000);
const DB_PATH = process.env.DB_PATH ?? "memory.db";
const TRANSPORT_PATH = "/messages";
const app = express();
app.use(cors());
app.use(express.json({ limit: "1mb" }));
const { db } = initDatabase(DB_PATH);
const server = new Server({ name: "shared-memory-mcp", version: "1.0.0" }, { capabilities: { tools: {} } });
function ensureArray(value) {
    return Array.isArray(value) ? value.filter((item) => typeof item === "string") : [];
}
function rowToMemory(row) {
    return {
        id: row.id,
        kind: row.kind,
        subject: row.subject ?? null,
        title: row.title,
        body: row.body,
        tags: JSON.parse(row.tags_json ?? "[]"),
        project_name: row.project_name ?? null,
        source: row.source ?? null,
        created_at: row.created_at,
        updated_at: row.updated_at,
    };
}
function textResult(text) {
    return { content: [{ type: "text", text }] };
}
server.setRequestHandler(ListToolsRequestSchema, async () => ({
    tools: [
        {
            name: "memory_upsert",
            description: "Create or replace a durable memory record for active-agent-managed recall.",
            inputSchema: {
                type: "object",
                properties: {
                    kind: { type: "string" },
                    title: { type: "string" },
                    body: { type: "string" },
                    subject: { type: "string" },
                    project_name: { type: "string" },
                    tags: { type: "array", items: { type: "string" } },
                    source: { type: "string" },
                },
                required: ["kind", "title", "body"],
            },
        },
        {
            name: "memory_search",
            description: "Search memories by semantic keywords using FTS-like LIKE filtering and metadata filters.",
            inputSchema: {
                type: "object",
                properties: {
                    query: { type: "string" },
                    kind: { type: "array", items: { type: "string" } },
                    project_name: { type: "string" },
                    limit: { type: "number" },
                },
                required: ["query"],
            },
        },
        {
            name: "memory_read",
            description: "Read a single memory record by id.",
            inputSchema: {
                type: "object",
                properties: { id: { type: "number" } },
                required: ["id"],
            },
        },
        {
            name: "memory_update",
            description: "Update one memory record by id.",
            inputSchema: {
                type: "object",
                properties: {
                    id: { type: "number" },
                    title: { type: "string" },
                    body: { type: "string" },
                    tags: { type: "array", items: { type: "string" } },
                    source: { type: "string" },
                },
                required: ["id"],
            },
        },
        {
            name: "memory_forget",
            description: "Delete a memory record by id.",
            inputSchema: {
                type: "object",
                properties: { id: { type: "number" } },
                required: ["id"],
            },
        },
    ],
}));
server.setRequestHandler(CallToolRequestSchema, async (request) => {
    const { name, arguments: args } = request.params;
    if (name === "memory_upsert") {
        const input = UpsertMemorySchema.parse(args);
        const tags = JSON.stringify(input.tags ?? []);
        const existing = db
            .prepare(`SELECT id FROM memories
         WHERE kind = ?
           AND COALESCE(subject, '') = COALESCE(?, '')
           AND title = ?
           AND COALESCE(project_name, '') = COALESCE(?, '')`)
            .get(input.kind, input.subject ?? null, input.title, input.project_name ?? null);
        if (existing?.id) {
            db.prepare(`UPDATE memories
         SET body = ?, tags_json = ?, source = ?, updated_at = CURRENT_TIMESTAMP
         WHERE id = ?`).run(input.body, tags, input.source ?? null, existing.id);
            return textResult(JSON.stringify({ action: "updated", id: existing.id }, null, 2));
        }
        const result = db.prepare(`INSERT INTO memories (kind, subject, title, body, tags_json, project_name, source)
       VALUES (?, ?, ?, ?, ?, ?, ?)`).run(input.kind, input.subject ?? null, input.title, input.body, tags, input.project_name ?? null, input.source ?? null);
        return textResult(JSON.stringify({ action: "created", id: Number(result.lastInsertRowid) }, null, 2));
    }
    if (name === "memory_search") {
        const input = SearchMemorySchema.parse(args);
        const limit = input.limit ?? 20;
        const terms = input.query.split(/\s+/).filter(Boolean);
        const where = [];
        const params = [];
        for (const term of terms) {
            where.push("(title LIKE ? OR body LIKE ? OR COALESCE(subject, '') LIKE ? OR COALESCE(tags_json, '') LIKE ?)");
            const like = `%${term}%`;
            params.push(like, like, like, like);
        }
        if (input.project_name) {
            where.push("project_name = ?");
            params.push(input.project_name);
        }
        if (input.kind && input.kind.length) {
            where.push(`kind IN (${input.kind.map(() => "?").join(",")})`);
            params.push(...input.kind);
        }
        const rows = db
            .prepare(`SELECT * FROM memories ${where.length ? `WHERE ${where.join(" AND ")}` : ""}
         ORDER BY updated_at DESC, id DESC
         LIMIT ?`)
            .all(...params, limit);
        return textResult(JSON.stringify({ count: rows.length, memories: rows.map(rowToMemory) }, null, 2));
    }
    if (name === "memory_read") {
        const id = zodNumber(args, "id");
        const row = db.prepare("SELECT * FROM memories WHERE id = ?").get(id);
        if (!row)
            throw new Error(`Memory ${id} not found`);
        return textResult(JSON.stringify(rowToMemory(row), null, 2));
    }
    if (name === "memory_update") {
        const input = UpdateMemorySchema.parse(args);
        const updates = [];
        const params = [];
        if (input.title) {
            updates.push("title = ?");
            params.push(input.title);
        }
        if (input.body) {
            updates.push("body = ?");
            params.push(input.body);
        }
        if (input.tags) {
            updates.push("tags_json = ?");
            params.push(JSON.stringify(input.tags));
        }
        if (input.source !== undefined) {
            updates.push("source = ?");
            params.push(input.source);
        }
        if (!updates.length)
            throw new Error("No update fields provided");
        const result = db.prepare(`UPDATE memories SET ${updates.join(", ")}, updated_at = CURRENT_TIMESTAMP WHERE id = ?`).run(...params, input.id);
        if (result.changes === 0)
            throw new Error(`Memory ${input.id} not found`);
        return textResult(JSON.stringify({ action: "updated", id: input.id }, null, 2));
    }
    if (name === "memory_forget") {
        const input = ForgetMemorySchema.parse(args);
        const result = db.prepare("DELETE FROM memories WHERE id = ?").run(input.id);
        if (result.changes === 0)
            throw new Error(`Memory ${input.id} not found`);
        return textResult(JSON.stringify({ action: "deleted", id: input.id }, null, 2));
    }
    throw new Error(`Unknown tool: ${name}`);
});
function zodNumber(args, key) {
    const value = args?.[key];
    if (typeof value !== "number" || !Number.isInteger(value) || value <= 0) {
        throw new Error(`Invalid ${key}`);
    }
    return value;
}
let transport = null;
app.get("/health", (_req, res) => res.json({ ok: true }));
app.get("/sse", async (_req, res) => {
    transport = new SSEServerTransport(TRANSPORT_PATH, res);
    await server.connect(transport);
});
app.post("/messages", async (req, res) => {
    if (!transport)
        return res.status(400).send("No active SSE session");
    await transport.handlePostMessage(req, res);
});
if (process.env.NODE_ENV !== "test") {
    app.listen(PORT, () => {
        console.log(`shared-memory-mcp listening on ${PORT} using ${path.resolve(DB_PATH)}`);
    });
}
export { app, db, server };
//# sourceMappingURL=index.js.map