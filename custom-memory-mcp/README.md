# shared-memory-mcp

A small, durable MCP server for active-agent-managed memory for Paperclip/business-brain.

What it does:
- stores durable memories in SQLite
- supports upsert, search, read, update, and forget
- is local-first and does not require secrets

Run:
```bash
npm install
npm run build
npm test
npm start
```

Config:
- PORT: defaults to 3000
- DB_PATH: defaults to memory.db

MCP transport:
- GET /sse
- POST /messages
- GET /health

Tools:
- memory_upsert
- memory_search
- memory_read
- memory_update
- memory_forget
