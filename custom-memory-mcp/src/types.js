import { z } from "zod";
export const AddPreferenceSchema = z.object({
    type: z.enum(["like", "dislike", "rule"]),
    content: z.string().describe("The preference or rule to remember"),
});
export const ProjectSchema = z.object({
    name: z.string().describe("The name of the project"),
    path: z.string().optional().describe("Local path to the project"),
    tech_stack: z
        .string()
        .optional()
        .describe("Technologies used in the project"),
    general_context: z
        .string()
        .optional()
        .describe("High-level overview of the project"),
});
export const AddDocumentSchema = z.object({
    projectName: z.string(),
    file_path: z.string(),
    summary: z.string(),
});
export const LogDecisionSchema = z.object({
    projectName: z.string(),
    decision: z.string(),
    rationale: z.string().optional(),
});
export const AddIdeaSchema = z.object({
    topic: z.string().optional(),
    description: z.string(),
});
export const TroubleshootingFixSchema = z.object({
    projectName: z.string(),
    error_signature: z.string(),
    solution: z.string(),
});
export const WorkflowCheckpointSchema = z.object({
    projectName: z.string(),
    current_status: z.string(),
    next_steps: z.string().optional(),
});
export const LessonLearnedSchema = z.object({
    mistake_context: z.string(),
    correction: z.string(),
});
export const SearchSchema = z.object({
    query: z.string(),
});
export const GetProjectContextSchema = z.object({
    projectName: z.string(),
});
//# sourceMappingURL=types.js.map