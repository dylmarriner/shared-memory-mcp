import Database from "better-sqlite3";
export interface MemoryDatabase {
    db: Database.Database;
}
export declare function initDatabase(dbPath: string): MemoryDatabase;
//# sourceMappingURL=database.d.ts.map