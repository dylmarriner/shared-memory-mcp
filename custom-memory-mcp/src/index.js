import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { SSEServerTransport } from "@modelcontextprotocol/sdk/server/sse.js";
import { CallToolRequestSchema, ListToolsRequestSchema, } from "@modelcontextprotocol/sdk/types.js";
import express from "express";
import cors from "cors";
import { AddPreferenceSchema, ProjectSchema, AddDocumentSchema, LogDecisionSchema, AddIdeaSchema, TroubleshootingFixSchema, WorkflowCheckpointSchema, LessonLearnedSchema, SearchSchema, GetProjectContextSchema, } from "./types.js";
import { initDatabase } from "./database.js";
const app = express();
app.use(cors());
const PORT = process.env.PORT || 3000;
// Authentication is handled by the network layer (Tailscale)
const db = initDatabase("memory.db");
const server = new Server({
    name: "custom-memory-mcp",
    version: "1.0.0",
}, {
    capabilities: {
        tools: {},
    },
});
// Helper to get project ID
const getProjectId = (name) => {
    const row = db.db
        .prepare("SELECT id FROM projects WHERE name = ?")
        .get(name);
    return row ? row.id : null;
};
server.setRequestHandler(ListToolsRequestSchema, async () => {
    return {
        tools: [
            {
                name: "add_preference",
                description: "Store user likes, dislikes, and strict rules",
                inputSchema: {
                    type: "object",
                    properties: {
                        type: { type: "string", enum: ["like", "dislike", "rule"] },
                        content: { type: "string" },
                    },
                    required: ["type", "content"],
                },
            },
            {
                name: "create_or_update_project",
                description: "Register or update project context",
                inputSchema: {
                    type: "object",
                    properties: {
                        name: { type: "string" },
                        path: { type: "string" },
                        tech_stack: { type: "string" },
                        general_context: { type: "string" },
                    },
                    required: ["name"],
                },
            },
            {
                name: "add_project_document",
                description: "Store document summaries for a project",
                inputSchema: {
                    type: "object",
                    properties: {
                        projectName: { type: "string" },
                        file_path: { type: "string" },
                        summary: { type: "string" },
                    },
                    required: ["projectName", "file_path", "summary"],
                },
            },
            {
                name: "log_decision",
                description: "Record architectural or business decisions",
                inputSchema: {
                    type: "object",
                    properties: {
                        projectName: { type: "string" },
                        decision: { type: "string" },
                        rationale: { type: "string" },
                    },
                    required: ["projectName", "decision"],
                },
            },
            {
                name: "add_idea",
                description: "Store random thoughts or potential features",
                inputSchema: {
                    type: "object",
                    properties: {
                        topic: { type: "string" },
                        description: { type: "string" },
                    },
                    required: ["description"],
                },
            },
            {
                name: "record_troubleshooting_fix",
                description: "Save solutions to bugs",
                inputSchema: {
                    type: "object",
                    properties: {
                        projectName: { type: "string" },
                        error_signature: { type: "string" },
                        solution: { type: "string" },
                    },
                    required: ["projectName", "error_signature", "solution"],
                },
            },
            {
                name: "save_workflow_checkpoint",
                description: "Save current project state to resume later",
                inputSchema: {
                    type: "object",
                    properties: {
                        projectName: { type: "string" },
                        current_status: { type: "string" },
                        next_steps: { type: "string" },
                    },
                    required: ["projectName", "current_status"],
                },
            },
            {
                name: "add_lesson_learned",
                description: "Log a correction or lesson learned",
                inputSchema: {
                    type: "object",
                    properties: {
                        mistake_context: { type: "string" },
                        correction: { type: "string" },
                    },
                    required: ["mistake_context", "correction"],
                },
            },
            {
                name: "get_project_context",
                description: "Retrieve full project context",
                inputSchema: {
                    type: "object",
                    properties: {
                        projectName: { type: "string" },
                    },
                    required: ["projectName"],
                },
            },
            {
                name: "global_brain_search",
                description: "Search across all memories",
                inputSchema: {
                    type: "object",
                    properties: {
                        query: { type: "string" },
                    },
                    required: ["query"],
                },
            },
        ],
    };
});
server.setRequestHandler(CallToolRequestSchema, async (request) => {
    const { name, arguments: args } = request.params;
    switch (name) {
        case "add_preference": {
            const { type, content } = AddPreferenceSchema.parse(args);
            db.db
                .prepare("INSERT INTO user_preferences (type, content) VALUES (?, ?)")
                .run(type, content);
            return {
                content: [{ type: "text", text: `Stored ${type}: ${content}` }],
            };
        }
        case "create_or_update_project": {
            const { name, path, tech_stack, general_context } = ProjectSchema.parse(args);
            db.db
                .prepare(`
        INSERT INTO projects (name, path, tech_stack, general_context) 
        VALUES (?, ?, ?, ?)
        ON CONFLICT(name) DO UPDATE SET 
          path=excluded.path, 
          tech_stack=excluded.tech_stack, 
          general_context=excluded.general_context
      `)
                .run(name, path || null, tech_stack || null, general_context || null);
            return {
                content: [
                    { type: "text", text: `Project '${name}' initialized/updated.` },
                ],
            };
        }
        case "add_project_document": {
            const { projectName, file_path, summary } = AddDocumentSchema.parse(args);
            const projectId = getProjectId(projectName);
            if (!projectId)
                throw new Error(`Project '${projectName}' not found.`);
            db.db
                .prepare("INSERT INTO project_documents (project_id, file_path, summary) VALUES (?, ?, ?)")
                .run(projectId, file_path, summary);
            return {
                content: [
                    {
                        type: "text",
                        text: `Saved summary for ${file_path} in project ${projectName}.`,
                    },
                ],
            };
        }
        case "log_decision": {
            const { projectName, decision, rationale } = LogDecisionSchema.parse(args);
            const projectId = getProjectId(projectName);
            if (!projectId)
                throw new Error(`Project '${projectName}' not found.`);
            db.db
                .prepare("INSERT INTO decisions_log (project_id, decision, rationale) VALUES (?, ?, ?)")
                .run(projectId, decision, rationale || null);
            return {
                content: [
                    { type: "text", text: `Decision logged for ${projectName}.` },
                ],
            };
        }
        case "add_idea": {
            const { topic, description } = AddIdeaSchema.parse(args);
            db.db
                .prepare("INSERT INTO ideas_vault (topic, description) VALUES (?, ?)")
                .run(topic || null, description);
            return { content: [{ type: "text", text: `Idea saved to vault.` }] };
        }
        case "record_troubleshooting_fix": {
            const { projectName, error_signature, solution } = TroubleshootingFixSchema.parse(args);
            const projectId = getProjectId(projectName);
            if (!projectId)
                throw new Error(`Project '${projectName}' not found.`);
            db.db
                .prepare("INSERT INTO troubleshooting_history (project_id, error_signature, solution) VALUES (?, ?, ?)")
                .run(projectId, error_signature, solution);
            return {
                content: [
                    {
                        type: "text",
                        text: `Troubleshooting fix recorded for ${projectName}.`,
                    },
                ],
            };
        }
        case "save_workflow_checkpoint": {
            const { projectName, current_status, next_steps } = WorkflowCheckpointSchema.parse(args);
            const projectId = getProjectId(projectName);
            if (!projectId)
                throw new Error(`Project '${projectName}' not found.`);
            db.db
                .prepare("INSERT INTO workflow_states (project_id, current_status, next_steps) VALUES (?, ?, ?)")
                .run(projectId, current_status, next_steps || null);
            return {
                content: [
                    {
                        type: "text",
                        text: `Workflow checkpoint saved for ${projectName}.`,
                    },
                ],
            };
        }
        case "add_lesson_learned": {
            const { mistake_context, correction } = LessonLearnedSchema.parse(args);
            db.db
                .prepare("INSERT INTO agent_lessons_learned (mistake_context, correction) VALUES (?, ?)")
                .run(mistake_context, correction);
            return { content: [{ type: "text", text: `Lesson learned recorded.` }] };
        }
        case "get_project_context": {
            const { projectName } = GetProjectContextSchema.parse(args);
            const project = db.db
                .prepare("SELECT * FROM projects WHERE name = ?")
                .get(projectName);
            if (!project)
                throw new Error(`Project '${projectName}' not found.`);
            const docs = db.db
                .prepare("SELECT * FROM project_documents WHERE project_id = ?")
                .all(project.id);
            const decisions = db.db
                .prepare("SELECT * FROM decisions_log WHERE project_id = ?")
                .all(project.id);
            const state = db.db
                .prepare("SELECT * FROM workflow_states WHERE project_id = ? ORDER BY timestamp DESC LIMIT 1")
                .get(project.id);
            const context = {
                project,
                documents: docs,
                decisions: decisions,
                last_workflow_state: state,
            };
            return {
                content: [{ type: "text", text: JSON.stringify(context, null, 2) }],
            };
        }
        case "global_brain_search": {
            const { query } = SearchSchema.parse(args);
            const results = db.db
                .prepare("SELECT * FROM global_memory_search WHERE content MATCH ?")
                .all(query);
            return {
                content: [{ type: "text", text: JSON.stringify(results, null, 2) }],
            };
        }
        default:
            throw new Error(`Unknown tool: ${name}`);
    }
});
// SSE Endpoints
let transport = null;
app.get("/sse", async (req, res) => {
    console.log("New SSE connection from Tailscale network");
    transport = new SSEServerTransport("/messages", res);
    await server.connect(transport);
});
app.post("/messages", async (req, res) => {
    if (!transport) {
        res.status(400).send("No SSE connection");
        return;
    }
    await transport.handlePostMessage(req, res);
});
app.listen(PORT, () => {
    console.log(`Memory MCP Server running on port ${PORT}`);
});
//# sourceMappingURL=index.js.map