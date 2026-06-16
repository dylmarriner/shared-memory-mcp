"""Background worker — classifies types, extracts entities, builds summaries, detects patterns."""

import asyncio
import json
import logging
from typing import Optional, Dict, Any, List

import redis.asyncio as aioredis
from sqlalchemy import text

from app.config import settings
from app.db import SessionLocal
from app.embeddings import get_embedding

log = logging.getLogger("nexus.memory.extract")

_CLASSIFY_PROMPT = """Classify this memory into exactly one type:
- world: a general fact or truth about the world (e.g. "Python uses indentation")
- experience: a specific event that happened (e.g. "user deployed the app on Tuesday")
- observation: an insight or derived pattern (e.g. "user tends to prefer concise answers")
- preference: a preference, opinion, or desire (e.g. "user likes dark mode")
- lesson: a correction, mistake, or lesson learned (e.g. "I was wrong about X, the correct answer is Y")

Memory: {content}

Reply with exactly one word."""

_ENTITY_PROMPT = """Extract named entities from this text. Return ONLY a JSON array.
Each object: {{"name": "...", "type": "person|place|organization|concept|technology|project|other"}}
Return [] if none found.

Text: {content}"""

_CONCLUSION_PROMPT = """Given this observation or lesson memory, extract a clear, concise conclusion (1 sentence).
Return only the conclusion text, nothing else.

Memory: {content}"""

_PATTERN_PROMPT = """Analyze these memories and identify any significant patterns or recurring themes.
Return 2-4 pattern observations as a JSON array of strings.

Memories:
{memories}

Return: ["Pattern 1...", "Pattern 2..."]"""

_SUMMARY_PROMPT = """Summarize the key knowledge, preferences, and context of this agent based on their memories.
Be specific and concise — this summary is loaded at the start of every session.

Agent: {agent_name}
Memory count: {count}

Most important memories:
{memories}

Conclusions:
{conclusions}

Write a dense, useful summary (150-250 words)."""


def _get_llm():
    if settings.openai_api_key:
        from openai import AsyncOpenAI
        return AsyncOpenAI(api_key=settings.openai_api_key)
    return None


async def _classify(content: str, llm) -> str:
    try:
        resp = await llm.chat.completions.create(
            model=settings.llm_model,
            messages=[{"role": "user", "content": _CLASSIFY_PROMPT.format(content=content[:2000])}],
            max_tokens=5,
            temperature=0,
        )
        t = resp.choices[0].message.content.strip().lower().split()[0]
        return t if t in ("world", "experience", "observation", "preference", "lesson") else "observation"
    except Exception as e:
        log.debug("Classify failed: %s", e)
        return "observation"


async def _extract_entities(content: str, llm) -> List[Dict[str, str]]:
    try:
        resp = await llm.chat.completions.create(
            model=settings.llm_model,
            messages=[{"role": "user", "content": _ENTITY_PROMPT.format(content=content[:2000])}],
            max_tokens=300,
            temperature=0,
        )
        parsed = json.loads(resp.choices[0].message.content.strip())
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


async def _extract_conclusion(content: str, llm) -> Optional[str]:
    try:
        resp = await llm.chat.completions.create(
            model=settings.llm_model,
            messages=[{"role": "user", "content": _CONCLUSION_PROMPT.format(content=content[:1000])}],
            max_tokens=100,
            temperature=0,
        )
        return resp.choices[0].message.content.strip()
    except Exception:
        return None


async def _detect_patterns(memories: List[str], llm) -> List[str]:
    if len(memories) < 5:
        return []
    try:
        mem_text = "\n".join(f"- {m[:200]}" for m in memories[:20])
        resp = await llm.chat.completions.create(
            model=settings.llm_model,
            messages=[{"role": "user", "content": _PATTERN_PROMPT.format(memories=mem_text)}],
            max_tokens=200,
            temperature=0.3,
        )
        parsed = json.loads(resp.choices[0].message.content.strip())
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


async def _build_summary(agent_name: str, agent_id: str, db, llm) -> Optional[str]:
    """Build a rolling summary for an agent and store it."""
    try:
        # Get memory count
        count_row = await db.execute(
            text("SELECT COUNT(*) FROM memories WHERE agent_id = CAST(:id AS uuid)"), {"id": agent_id}
        )
        count = count_row.scalar() or 0
        if count < 5:
            return None

        # Get top memories by importance
        m_rows = await db.execute(text("""
            SELECT content, memory_type FROM memories
            WHERE agent_id = CAST(:id AS uuid)
            ORDER BY importance DESC, created_at DESC
            LIMIT 20
        """), {"id": agent_id})
        memories = [f"[{r.memory_type}] {r.content}" for r in m_rows.fetchall()]

        # Get conclusions
        c_rows = await db.execute(text("""
            SELECT content FROM conclusions
            WHERE agent_id = CAST(:id AS uuid)
            ORDER BY created_at DESC LIMIT 10
        """), {"id": agent_id})
        conclusions = [r.content for r in c_rows.fetchall()]

        resp = await llm.chat.completions.create(
            model=settings.llm_model,
            messages=[{"role": "user", "content": _SUMMARY_PROMPT.format(
                agent_name=agent_name,
                count=count,
                memories="\n".join(f"- {m}" for m in memories),
                conclusions="\n".join(f"- {c}" for c in conclusions) or "(none yet)",
            )}],
            max_tokens=350,
            temperature=0.2,
        )
        summary = resp.choices[0].message.content.strip()

        # Store summary
        await db.execute(text("""
            INSERT INTO summaries (agent_id, content, memory_count)
            VALUES (CAST(:agent_id AS uuid), :content, :count)
        """), {"agent_id": agent_id, "content": summary, "count": count})
        await db.commit()

        log.info("Built summary for agent %s (%d memories)", agent_name, count)
        return summary
    except Exception as e:
        log.warning("Summary build failed for %s: %s", agent_name, e)
        return None


async def _process_job(job: Dict[str, Any], llm, processed_count: list):
    memory_id = job["memory_id"]
    content = job["content"]
    agent_id_name = job.get("agent_id")

    updates: Dict[str, Any] = {}

    if job.get("needs_embedding"):
        emb = await get_embedding(content)
        if emb:
            updates["embedding"] = str(emb)

    memory_type = "observation"
    if job.get("needs_classification") and llm:
        memory_type = await _classify(content, llm)
        updates["memory_type"] = memory_type

    async with SessionLocal() as db:
        if updates:
            set_clause = ", ".join(f"{k} = :{k}" for k in updates)
            await db.execute(
                text(f"UPDATE memories SET {set_clause} WHERE id = CAST(:id AS uuid)"),
                {"id": memory_id, **updates},
            )
            await db.commit()

        if llm and agent_id_name:
            agent_row = await db.execute(
                text("SELECT id FROM agents WHERE name = :name"), {"name": agent_id_name}
            )
            agent = agent_row.fetchone()
            agent_uuid = str(agent.id) if agent else None

            # Extract entities
            entities = await _extract_entities(content, llm)
            for ent in entities[:10]:
                name = (ent.get("name") or "").strip()
                etype = ent.get("type", "other")
                if not name or not agent_uuid:
                    continue
                try:
                    await db.execute(text("""
                        INSERT INTO entities (name, entity_type, agent_id)
                        VALUES (:name, :etype, CAST(:aid AS uuid))
                        ON CONFLICT (name, agent_id) DO NOTHING
                    """), {"name": name, "etype": etype, "aid": agent_uuid})
                except Exception:
                    pass
            if agent_uuid:
                await db.commit()

            # Extract conclusion for observation/lesson types
            if memory_type in ("observation", "lesson") and agent_uuid:
                conclusion = await _extract_conclusion(content, llm)
                if conclusion:
                    await db.execute(text("""
                        INSERT INTO conclusions (agent_id, content, conclusion_type)
                        VALUES (CAST(:aid AS uuid), :content, :ctype)
                    """), {"aid": agent_uuid, "content": conclusion, "ctype": memory_type})
                    await db.commit()

            # Auto-represent: check if 10+ new memories since last representation
            if agent_uuid:
                rep_row = await db.execute(text("""
                    SELECT a.represented_at, COUNT(m.id) AS new_count
                    FROM agents a
                    LEFT JOIN memories m ON m.agent_id = a.id
                        AND (a.represented_at IS NULL OR m.created_at > a.represented_at)
                    WHERE a.id = CAST(:id AS uuid)
                    GROUP BY a.represented_at
                """), {"id": agent_uuid})
                rep = rep_row.fetchone()
                if rep and (rep.new_count or 0) >= 10:
                    from app.agents.peer import build_representation
                    await build_representation(db, agent_id_name)

    # Every 20 processed jobs, run pattern detection and summary update
    processed_count[0] += 1
    if processed_count[0] % 20 == 0 and llm and agent_id_name:
        async with SessionLocal() as db2:
            try:
                # Get recent memories for pattern detection
                m_rows = await db2.execute(text("""
                    SELECT content FROM memories m
                    JOIN agents a ON m.agent_id = a.id
                    WHERE a.name = :name
                    ORDER BY m.created_at DESC LIMIT 30
                """), {"name": agent_id_name})
                recent = [r.content for r in m_rows.fetchall()]
                patterns = await _detect_patterns(recent, llm)

                for pattern in patterns:
                    # Store pattern as observation if not already known
                    exists = await db2.execute(text("""
                        SELECT 1 FROM memories m JOIN agents a ON m.agent_id = a.id
                        WHERE a.name = :name AND LOWER(m.content) LIKE :like
                        LIMIT 1
                    """), {"name": agent_id_name, "like": f"%{pattern[:50].lower()}%"})
                    if not exists.fetchone():
                        agent_r = await db2.execute(
                            text("SELECT id FROM agents WHERE name = :name"), {"name": agent_id_name}
                        )
                        arow = agent_r.fetchone()
                        if arow:
                            emb = await get_embedding(pattern)
                            await db2.execute(text("""
                                INSERT INTO memories (agent_id, content, memory_type, importance, embedding)
                                VALUES (CAST(:aid AS uuid), :content, 'observation', 0.75, :emb)
                            """), {"aid": str(arow.id), "content": f"[Pattern] {pattern}", "emb": str(emb) if emb else None})
                            await db2.commit()
                            log.info("Pattern stored for %s: %s", agent_id_name, pattern[:60])

                # Update rolling summary every 20 jobs
                agent_r = await db2.execute(
                    text("SELECT id FROM agents WHERE name = :name"), {"name": agent_id_name}
                )
                arow = agent_r.fetchone()
                if arow:
                    await _build_summary(agent_id_name, str(arow.id), db2, llm)
            except Exception as e:
                log.debug("Background analysis failed: %s", e)

    log.debug("Processed %s: type=%s", memory_id[:8], updates.get("memory_type", "unchanged"))


async def run_worker():
    """Blocking extraction + consolidation worker loop."""
    log.info("Nexus worker starting")
    llm = _get_llm()
    if llm:
        log.info("LLM enabled: %s", settings.llm_model)
    else:
        log.info("No LLM key — running embedding-only mode")

    redis_client = aioredis.from_url(settings.redis_url)
    processed_count = [0]

    while True:
        try:
            item = await redis_client.blpop(["nexus:extract", "nexus:consolidate"], timeout=5)
            if item is None:
                continue

            queue, data = item
            if queue == b"nexus:consolidate":
                async with SessionLocal() as db:
                    stats = await consolidate(db)
                    log.info("Consolidation: %s", stats)
            else:
                job = json.loads(data)
                await _process_job(job, llm, processed_count)

        except asyncio.CancelledError:
            break
        except ConnectionError as e:
            log.warning("Redis connection error: %s — retrying in 5s", e)
            await asyncio.sleep(5)
        except Exception as e:
            log.error("Worker error: %s", e)
            await asyncio.sleep(1)

    await redis_client.aclose()
    log.info("Worker stopped")


# Import here to avoid circular imports
from app.memory.consolidate import consolidate
