import { z } from "zod";
export declare const AddPreferenceSchema: z.ZodObject<{
    type: z.ZodEnum<{
        like: "like";
        dislike: "dislike";
        rule: "rule";
    }>;
    content: z.ZodString;
}, z.core.$strip>;
export declare const ProjectSchema: z.ZodObject<{
    name: z.ZodString;
    path: z.ZodOptional<z.ZodString>;
    tech_stack: z.ZodOptional<z.ZodString>;
    general_context: z.ZodOptional<z.ZodString>;
}, z.core.$strip>;
export declare const AddDocumentSchema: z.ZodObject<{
    projectName: z.ZodString;
    file_path: z.ZodString;
    summary: z.ZodString;
}, z.core.$strip>;
export declare const LogDecisionSchema: z.ZodObject<{
    projectName: z.ZodString;
    decision: z.ZodString;
    rationale: z.ZodOptional<z.ZodString>;
}, z.core.$strip>;
export declare const AddIdeaSchema: z.ZodObject<{
    topic: z.ZodOptional<z.ZodString>;
    description: z.ZodString;
}, z.core.$strip>;
export declare const TroubleshootingFixSchema: z.ZodObject<{
    projectName: z.ZodString;
    error_signature: z.ZodString;
    solution: z.ZodString;
}, z.core.$strip>;
export declare const WorkflowCheckpointSchema: z.ZodObject<{
    projectName: z.ZodString;
    current_status: z.ZodString;
    next_steps: z.ZodOptional<z.ZodString>;
}, z.core.$strip>;
export declare const LessonLearnedSchema: z.ZodObject<{
    mistake_context: z.ZodString;
    correction: z.ZodString;
}, z.core.$strip>;
export declare const SearchSchema: z.ZodObject<{
    query: z.ZodString;
}, z.core.$strip>;
export declare const GetProjectContextSchema: z.ZodObject<{
    projectName: z.ZodString;
}, z.core.$strip>;
//# sourceMappingURL=types.d.ts.map