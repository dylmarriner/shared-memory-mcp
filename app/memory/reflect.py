"""LLM-driven reflection synthesis over recalled memories."""

import logging
from typing import List, Optional

from app.models.api import MemoryResult, MemoryReflectRequest, MemoryReflectResponse
from app.config import settings

log = logging.getLogger("nexus.memory.reflect")

_PROMPT = """You are a memory synthesis engine. Given a question and a set of retrieved memories, produce a structured reflection.

Question: {query}{ctx}

Retrieved memories ({count}):
{memories}

Synthesize a clear, insightful reflection that:
1. Directly answers the question from the evidence
2. Identifies patterns or recurring themes
3. Notes contradictions or gaps
4. Draws actionable conclusions

Be concise and factual."""


def _llm():
    if settings.openai_api_key:
        from openai import AsyncOpenAI
        return AsyncOpenAI(api_key=settings.openai_api_key)
    if settings.anthropic_api_key:
        from anthropic import AsyncAnthropic
        return AsyncAnthropic(api_key=settings.anthropic_api_key)
    return None


def _get_llm():
    """Use DeepSeek for extraction if configured, fall back to OpenAI."""
    if settings.deepseek_api_key:
        from openai import AsyncOpenAI
        return AsyncOpenAI(
            api_key=settings.deepseek_api_key,
            base_url=settings.deepseek_base_url
        )
    if settings.openai_api_key:
        from openai import AsyncOpenAI
        return AsyncOpenAI(api_key=settings.openai_api_key)
    return None

async def reflect(
    req: MemoryReflectRequest,
    recalled: List[MemoryResult],
) -> MemoryReflectResponse:
    if not recalled:
        return MemoryReflectResponse(reflection="No relevant memories found.", based_on=[])

    client = _llm()
    if client is None:
        summary = "\n".join(f"- [{m.memory_type}] {m.content}" for m in recalled[:10])
        return MemoryReflectResponse(
            reflection=f"Memory summary ({len(recalled)} results):\n{summary}",
            based_on=recalled[:10],
        )

    depth_tokens = {"low": 150, "mid": 400, "high": 900}
    max_tokens = depth_tokens.get(req.depth, 400)

    mem_text = "\n".join(
        f"{i+1}. [{m.memory_type}] {m.content[:500]}" for i, m in enumerate(recalled[:15])
    )
    ctx_str = f"\nContext: {req.context}" if req.context else ""

    try:
        if settings.openai_api_key:
            resp = await client.chat.completions.create(
                model=settings.llm_model,
                messages=[{"role": "user", "content": _PROMPT.format(
                    query=req.query, ctx=ctx_str, count=len(recalled), memories=mem_text
                )}],
                max_tokens=max_tokens,
                temperature=0.3,
            )
            text_out = resp.choices[0].message.content.strip()
        else:
            msg = await client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=max_tokens,
                messages=[{"role": "user", "content": _PROMPT.format(
                    query=req.query, ctx=ctx_str, count=len(recalled), memories=mem_text
                )}],
            )
            text_out = msg.content[0].text.strip()

        return MemoryReflectResponse(reflection=text_out, based_on=recalled[:10])
    except Exception as e:
        log.warning("Reflect LLM call failed: %s", e)
        fallback = "\n".join(f"- {m.content[:200]}" for m in recalled[:5])
        return MemoryReflectResponse(
            reflection=f"Top {min(5, len(recalled))} memories:\n{fallback}",
            based_on=recalled[:5],
        )
