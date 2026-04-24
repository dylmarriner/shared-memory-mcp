import { initDatabase } from "../database.js";
const dbPath = "./test-memory.db";
const { db } = initDatabase(dbPath);
db.prepare(`INSERT INTO memories (kind, title, body, tags_json, project_name, source)
   VALUES (?, ?, ?, ?, ?, ?)`).run("lesson", "Remember the caveat", "Use durable SQLite, not in-memory state.", JSON.stringify(["test", "durable"]), "paperclip", "smoke");
const row = db.prepare("SELECT * FROM memories WHERE project_name = ?").get("paperclip");
if (!row || row.title !== "Remember the caveat") {
    throw new Error("Smoke test failed to read inserted memory");
}
console.log("smoke ok");
//# sourceMappingURL=smoke.js.map