import { z } from "zod";
export declare const UpsertMemorySchema: z.ZodObject<{
    kind: z.ZodEnum<{
        preference: "preference";
        project: "project";
        document: "document";
        decision: "decision";
        idea: "idea";
        fix: "fix";
        checkpoint: "checkpoint";
        lesson: "lesson";
        asset: "asset";
        note: "note";
    }>;
    title: z.ZodString;
    body: z.ZodString;
    subject: z.ZodOptional<z.ZodString>;
    project_name: z.ZodOptional<z.ZodString>;
    tags: z.ZodOptional<z.ZodArray<z.ZodString>>;
    source: z.ZodOptional<z.ZodString>;
}, z.core.$strip>;
export declare const SearchMemorySchema: z.ZodObject<{
    query: z.ZodString;
    kind: z.ZodOptional<z.ZodArray<z.ZodString>>;
    project_name: z.ZodOptional<z.ZodString>;
    limit: z.ZodOptional<z.ZodNumber>;
}, z.core.$strip>;
export declare const UpdateMemorySchema: z.ZodObject<{
    id: z.ZodNumber;
    title: z.ZodOptional<z.ZodString>;
    body: z.ZodOptional<z.ZodString>;
    tags: z.ZodOptional<z.ZodArray<z.ZodString>>;
    source: z.ZodOptional<z.ZodString>;
}, z.core.$strip>;
export declare const ForgetMemorySchema: z.ZodObject<{
    id: z.ZodNumber;
}, z.core.$strip>;
