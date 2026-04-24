import { z } from "zod";
export const UpsertMemorySchema = z.object({
    kind: z.enum([
        "preference",
        "project",
        "document",
        "decision",
        "idea",
        "fix",
        "checkpoint",
        "lesson",
        "asset",
        "note",
    ]),
    title: z.string().min(1),
    body: z.string().min(1),
    subject: z.string().min(1).optional(),
    project_name: z.string().min(1).optional(),
    tags: z.array(z.string().min(1)).optional(),
    source: z.string().min(1).optional(),
});
export const SearchMemorySchema = z.object({
    query: z.string().min(1),
    kind: z.array(z.string()).optional(),
    project_name: z.string().optional(),
    limit: z.number().int().positive().max(100).optional(),
});
export const UpdateMemorySchema = z.object({
    id: z.number().int().positive(),
    title: z.string().min(1).optional(),
    body: z.string().min(1).optional(),
    tags: z.array(z.string().min(1)).optional(),
    source: z.string().min(1).optional(),
});
export const ForgetMemorySchema = z.object({
    id: z.number().int().positive(),
});
//# sourceMappingURL=schemas.js.map