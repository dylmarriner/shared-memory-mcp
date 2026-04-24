---
name: business-partner-memory
description: Use when you need to store or retrieve long-term project context, user preferences, decisions, documents, workflow checkpoints, lessons learned, or ideas through the Robbie memory MCP server.
---

# Business Partner Memory

Use this skill when working with the Robbie memory system in `/home/kubuntux/Documents/robbie`.

## When to use

- The user states a preference or rule.
- The user corrects a mistake.
- The user starts or resumes a project.
- The user wants context from previous work.
- The user asks to save a decision, document summary, checkpoint, or lesson learned.

## Companion server

This skill is backed by the `custom-memory-mcp` server in the Robbie repo.

Server capabilities:
- `add_preference`
- `create_or_update_project`
- `add_project_document`
- `log_decision`
- `add_idea`
- `record_troubleshooting_fix`
- `save_workflow_checkpoint`
- `add_lesson_learned`
- `get_project_context`
- `global_brain_search`

## Workflow

1. Capture the user’s preference, decision, or correction.
2. Save it using the relevant memory tool.
3. If the user resumes a project, retrieve context first.
4. If you discover a recurring correction, treat it as a lesson learned.

## Retrieval strategy

Before complex work:
- search the brain for relevant terms
- fetch the project context if a project name is known
- apply any rules, preferences, or prior decisions before continuing

## Cautions

- Do not invent tool names that the server does not expose.
- Do not claim something is stored unless the memory tool was actually called.
- Keep project summaries concise and specific.
