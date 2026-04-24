import Database from "better-sqlite3";

export type MemoryKind =
  | "preference"
  | "project"
  | "document"
  | "decision"
  | "idea"
  | "fix"
  | "checkpoint"
  | "lesson"
  | "asset"
  | "note";

export interface MemoryRecord {
  id: number;
  kind: MemoryKind;
  subject: string | null;
  title: string;
  body: string;
  tags: string[];
  project_name: string | null;
  source: string | null;
  created_at: string;
  updated_at: string;
}

export interface DatabaseHandle {
  db: Database.Database;
}
