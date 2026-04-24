import Database from "better-sqlite3";
import path from "path";
export function initDatabase(dbPath) {
    const db = new Database(dbPath);
    // Enable WAL mode for concurrency
    db.pragma("journal_mode = WAL");
    // Create tables
    db.exec(`
    CREATE TABLE IF NOT EXISTS user_preferences (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      type TEXT NOT NULL, -- like, dislike, rule
      content TEXT NOT NULL,
      timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS projects (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      name TEXT NOT NULL UNIQUE,
      path TEXT,
      tech_stack TEXT,
      general_context TEXT,
      timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS project_documents (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      project_id INTEGER,
      file_path TEXT NOT NULL,
      summary TEXT NOT NULL,
      timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
      FOREIGN KEY(project_id) REFERENCES projects(id)
    );

    CREATE TABLE IF NOT EXISTS decisions_log (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      project_id INTEGER,
      decision TEXT NOT NULL,
      rationale TEXT,
      timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
      FOREIGN KEY(project_id) REFERENCES projects(id)
    );

    CREATE TABLE IF NOT EXISTS ideas_vault (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      topic TEXT,
      description TEXT NOT NULL,
      timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS sops (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      task_name TEXT NOT NULL UNIQUE,
      procedure_steps TEXT NOT NULL,
      timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS communication_style (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      context TEXT,
      tone_rules TEXT,
      formatting_rules TEXT,
      timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS agent_lessons_learned (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      mistake_context TEXT NOT NULL,
      correction TEXT NOT NULL,
      timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS workflow_states (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      project_id INTEGER,
      current_status TEXT NOT NULL,
      next_steps TEXT,
      timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
      FOREIGN KEY(project_id) REFERENCES projects(id)
    );

    CREATE TABLE IF NOT EXISTS troubleshooting_history (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      project_id INTEGER,
      error_signature TEXT NOT NULL,
      solution TEXT NOT NULL,
      timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
      FOREIGN KEY(project_id) REFERENCES projects(id)
    );

    CREATE TABLE IF NOT EXISTS goals_and_milestones (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      project_id INTEGER,
      description TEXT NOT NULL,
      status TEXT DEFAULT 'pending',
      target_date TEXT,
      timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
      FOREIGN KEY(project_id) REFERENCES projects(id)
    );

    CREATE TABLE IF NOT EXISTS people_and_roles (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      name TEXT NOT NULL,
      role TEXT,
      notes TEXT,
      timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS core_principles (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      domain TEXT,
      principle_description TEXT NOT NULL,
      timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS environment_context (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      category TEXT NOT NULL,
      details TEXT NOT NULL,
      timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS reusable_assets (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      type TEXT,
      tags TEXT,
      content TEXT NOT NULL,
      timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    );

    -- FTS5 Virtual Table for Global Search
    CREATE VIRTUAL TABLE IF NOT EXISTS global_memory_search USING fts5(
      content,
      source_table UNINDEXED,
      source_id UNINDEXED
    );
  `);
    // Triggers to keep FTS table in sync (simplified example for preferences)
    db.exec(`
    CREATE TRIGGER IF NOT EXISTS after_pref_insert AFTER INSERT ON user_preferences BEGIN
      INSERT INTO global_memory_search(content, source_table, source_id) 
      VALUES (new.content, 'user_preferences', new.id);
    END;
  `);
    return { db };
}
//# sourceMappingURL=database.js.map