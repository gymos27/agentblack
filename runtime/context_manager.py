"""
AgentBlack Vnext — Ultimate Context Manager (UCM)
Implements the Write-Manage-Read memory loop.

Architecture:
    ┌─────────────┐
    │ Working Mem  │  ← LLM context window (ephemeral)
    ├─────────────┤
    │ Scratchpad   │  ← File-based (survives sessions)
    ├─────────────┤
    │ Episodic     │  ← SQLite (per-session observations)
    ├─────────────┤
    │ Semantic     │  ← SQLite + embeddings (cross-session facts)
    ├─────────────┤
    │ Procedural   │  ← SQLite (persona, rules, behaviors)
    └─────────────┘

The ContextController orchestrates the Write → Manage → Read cycle
around every LLM call.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from runtime.state_store import StateStore
from runtime.scratchpad import ScratchpadManager

logger = logging.getLogger("agent_black.runtime.context_manager")

# Simple token estimation: ~4 chars per token (conservative)
CHARS_PER_TOKEN = 4
DEFAULT_CONTEXT_BUDGET_TOKENS = 100_000  # ~400K chars safe for Gemini 2.5 Flash


@dataclass
class ContextBudget:
    """Tracks token budget across context sections."""
    max_tokens: int = DEFAULT_CONTEXT_BUDGET_TOKENS
    system_tokens: int = 0
    scratchpad_tokens: int = 0
    episodic_tokens: int = 0
    semantic_tokens: int = 0
    procedural_tokens: int = 0
    tool_result_tokens: int = 0

    @property
    def used(self) -> int:
        return (
            self.system_tokens
            + self.scratchpad_tokens
            + self.episodic_tokens
            + self.semantic_tokens
            + self.procedural_tokens
            + self.tool_result_tokens
        )

    @property
    def remaining(self) -> int:
        return max(0, self.max_tokens - self.used)

    @property
    def utilization(self) -> float:
        return self.used / self.max_tokens if self.max_tokens > 0 else 0.0


def estimate_tokens(text: str) -> int:
    """Estimate token count from text using character heuristic."""
    return max(1, len(text) // CHARS_PER_TOKEN)


@dataclass
class ContextWindow:
    """The assembled context to inject into the LLM prompt."""
    system_prompt: str = ""
    scratchpad_section: str = ""
    episodic_section: str = ""
    semantic_section: str = ""
    procedural_section: str = ""
    user_message: str = ""
    tool_results_section: str = ""
    budget: ContextBudget = field(default_factory=ContextBudget)

    def render_augmented_prompt(self) -> str:
        """
        Render the full augmented user prompt with all context sections.
        The system prompt is injected separately via the LLM client.
        """
        parts = []

        if self.procedural_section:
            parts.append(self.procedural_section)

        if self.scratchpad_section:
            parts.append(self.scratchpad_section)

        if self.semantic_section:
            parts.append(self.semantic_section)

        if self.episodic_section:
            parts.append(self.episodic_section)

        if self.tool_results_section:
            parts.append(self.tool_results_section)

        if self.user_message:
            parts.append(self.user_message)

        return "\n\n".join(parts)


class MemoryPager:
    """
    Loads and unloads memory chunks between persistent storage and the
    context window. Respects token budgets.
    """

    def __init__(self, *, store: StateStore, scratchpad: ScratchpadManager) -> None:
        self._store = store
        self._scratchpad = scratchpad

    def load_scratchpad(self) -> str:
        """Load the entire scratchpad as a context section."""
        return self._scratchpad.snapshot()

    def load_episodic(
        self,
        *,
        session_id: str,
        max_entries: int = 40,
        max_tokens: int = 20_000,
    ) -> str:
        """
        Load recent episodic memories for the current session.
        Truncates to fit within token budget.
        """
        rows = self._store.list_memories_by_type(
            session_id=session_id,
            memory_type="episodic",
            limit=max_entries,
            order="DESC",
        )
        if not rows:
            return ""

        lines = ["[EPISODIC MEMORY - Recent Observations]"]
        total_tokens = estimate_tokens(lines[0])

        # Reverse to show chronological order (oldest first)
        for row in reversed(rows):
            entry = f"- {row['content']}"
            entry_tokens = estimate_tokens(entry)
            if total_tokens + entry_tokens > max_tokens:
                lines.append("- ... (earlier memories truncated)")
                break
            lines.append(entry)
            total_tokens += entry_tokens

        lines.append("[/EPISODIC MEMORY]")
        return "\n".join(lines)

    def load_semantic(
        self,
        *,
        session_id: str,
        query_embedding: Optional[List[float]] = None,
        max_entries: int = 10,
        max_tokens: int = 5_000,
    ) -> str:
        """
        Load semantic memories. If query_embedding is provided, use vector search.
        Otherwise load most recent semantic memories.
        """
        if query_embedding:
            results = self._store.search_memories(
                session_id=session_id,
                query_embedding=query_embedding,
                top_k=max_entries,
            )
            if not results:
                return ""
            lines = ["[SEMANTIC MEMORY - Relevant Facts]"]
            total_tokens = estimate_tokens(lines[0])
            for r in results:
                if r.get("similarity", 0) < 0.3:
                    continue
                entry = f"- {r['content']} (relevance: {r['similarity']:.2f})"
                entry_tokens = estimate_tokens(entry)
                if total_tokens + entry_tokens > max_tokens:
                    break
                lines.append(entry)
                total_tokens += entry_tokens
            lines.append("[/SEMANTIC MEMORY]")
            return "\n".join(lines) if len(lines) > 2 else ""
        else:
            rows = self._store.list_memories_by_type(
                session_id=session_id,
                memory_type="semantic",
                limit=max_entries,
                order="DESC",
            )
            if not rows:
                return ""
            lines = ["[SEMANTIC MEMORY - Known Facts]"]
            total_tokens = estimate_tokens(lines[0])
            for row in rows:
                entry = f"- {row['content']}"
                entry_tokens = estimate_tokens(entry)
                if total_tokens + entry_tokens > max_tokens:
                    break
                lines.append(entry)
                total_tokens += entry_tokens
            lines.append("[/SEMANTIC MEMORY]")
            return "\n".join(lines) if len(lines) > 2 else ""

    def load_procedural(self) -> str:
        """Load procedural memory (persona, rules, behaviors)."""
        rows = self._store.get_procedural_memory()
        if not rows:
            return ""
        lines = ["[PROCEDURAL MEMORY]"]
        for row in rows:
            lines.append(f"### {row['name']}\n{row['content']}")
        lines.append("[/PROCEDURAL MEMORY]")
        return "\n\n".join(lines)


class ContextController:
    """
    The brain of the UCM. Orchestrates the Write → Manage → Read cycle.

    Usage in Orchestrator:
        ucm = ContextController(store=store, scratchpad=scratchpad, config=config)

        # BEFORE LLM call (Read phase):
        ctx = ucm.build_context(session_id=sid, user_message=msg, system_prompt=prompt)

        # AFTER LLM response (Write phase):
        ucm.write_observation(session_id=sid, content="User asked about X, I responded with Y")

        # PERIODICALLY (Manage phase):
        ucm.manage(session_id=sid)
    """

    def __init__(
        self,
        *,
        store: StateStore,
        scratchpad: ScratchpadManager,
        embed_fn: Optional[Callable[[str], List[float]]] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> None:
        self._store = store
        self._scratchpad = scratchpad
        self._pager = MemoryPager(store=store, scratchpad=scratchpad)
        self._embed_fn = embed_fn  # GeminiClient.embed_text
        self._config = config or {}
        self._compression_threshold = int(
            self._config.get("ucm_compression_threshold", 50)
        )
        self._max_episodic_entries = int(
            self._config.get("ucm_max_episodic_entries", 500)
        )
        logger.info(
            "UCM initialized (compression_threshold=%d, max_episodic=%d)",
            self._compression_threshold,
            self._max_episodic_entries,
        )

    # ── READ PHASE ─────────────────────────────────────────────────────
    def build_context(
        self,
        *,
        session_id: str,
        user_message: str,
        system_prompt: str,
        tool_results: Optional[str] = None,
        max_tokens: int = DEFAULT_CONTEXT_BUDGET_TOKENS,
    ) -> ContextWindow:
        """
        Assemble the optimal context window for the next LLM call.
        Reads from all memory tiers and respects the token budget.
        """
        budget = ContextBudget(max_tokens=max_tokens)

        # 1. System prompt (always included, always first priority)
        budget.system_tokens = estimate_tokens(system_prompt)

        # 2. Procedural memory (persona, rules)
        procedural = self._pager.load_procedural()
        budget.procedural_tokens = estimate_tokens(procedural) if procedural else 0

        # 3. Scratchpad (high priority — agent's working notes)
        scratchpad = self._pager.load_scratchpad()
        budget.scratchpad_tokens = estimate_tokens(scratchpad) if scratchpad else 0

        # 4. Semantic memory (relevant facts via embedding similarity)
        query_embedding = None
        if self._embed_fn and user_message:
            try:
                query_embedding = self._embed_fn(user_message)
            except Exception as e:
                logger.warning("Embedding failed, falling back to recency: %s", e)

        semantic_budget = min(10_000, budget.remaining // 3)
        semantic = self._pager.load_semantic(
            session_id=session_id,
            query_embedding=query_embedding,
            max_tokens=semantic_budget,
        )
        budget.semantic_tokens = estimate_tokens(semantic) if semantic else 0

        # 5. Episodic memory (recent observations)
        episodic_budget = min(10_000, budget.remaining // 3)
        episodic = self._pager.load_episodic(
            session_id=session_id,
            max_tokens=episodic_budget,
        )
        budget.episodic_tokens = estimate_tokens(episodic) if episodic else 0

        # 6. Tool results (if any from this turn)
        tool_section = ""
        if tool_results:
            tool_section = f"[TOOL RESULTS]\n{tool_results}\n[/TOOL RESULTS]"
            budget.tool_result_tokens = estimate_tokens(tool_section)

        ctx = ContextWindow(
            system_prompt=system_prompt,
            scratchpad_section=scratchpad,
            episodic_section=episodic,
            semantic_section=semantic,
            procedural_section=procedural,
            user_message=user_message,
            tool_results_section=tool_section,
            budget=budget,
        )

        logger.debug(
            "Context built: %d tokens used / %d max (%.1f%% utilization) "
            "[sys=%d, proc=%d, scratch=%d, sem=%d, epi=%d, tools=%d]",
            budget.used,
            budget.max_tokens,
            budget.utilization * 100,
            budget.system_tokens,
            budget.procedural_tokens,
            budget.scratchpad_tokens,
            budget.semantic_tokens,
            budget.episodic_tokens,
            budget.tool_result_tokens,
        )
        return ctx

    # ── WRITE PHASE ────────────────────────────────────────────────────
    def write_observation(
        self,
        *,
        session_id: str,
        content: str,
        task_id: Optional[str] = None,
        memory_type: str = "episodic",
        embed: bool = False,
    ) -> str:
        """
        Write a new observation to episodic or semantic memory.
        Called after each LLM turn to capture what happened.
        """
        embedding = None
        if embed and self._embed_fn:
            try:
                embedding = self._embed_fn(content)
            except Exception as e:
                logger.warning("Embedding generation failed: %s", e)

        mid = self._store.add_memory(
            session_id=session_id,
            memory_type=memory_type,
            content=content,
            task_id=task_id,
            embedding=embedding,
        )
        logger.debug("Wrote %s memory: %s (%.50s...)", memory_type, mid, content)
        return mid

    def write_semantic_fact(
        self,
        *,
        session_id: str,
        content: str,
        task_id: Optional[str] = None,
    ) -> str:
        """Write a fact to semantic memory (always embedded for retrieval)."""
        return self.write_observation(
            session_id=session_id,
            content=content,
            task_id=task_id,
            memory_type="semantic",
            embed=True,
        )

    def write_user_profile(self, *, key: str, value: str) -> None:
        """Write a user profile entry to procedural memory."""
        self._store.upsert_procedural_memory(
            name=f"user_profile:{key}",
            content=value,
        )
        logger.info("Updated user profile: %s = %s", key, value)

    def get_user_profile(self) -> Dict[str, str]:
        """Get all user profile entries from procedural memory."""
        rows = self._store.get_procedural_memory()
        profile: Dict[str, str] = {}
        for row in rows:
            name = row["name"]
            if name.startswith("user_profile:"):
                key = name[len("user_profile:"):]
                profile[key] = row["content"]
        return profile

    # ── MANAGE PHASE ───────────────────────────────────────────────────
    def manage(self, *, session_id: str) -> Dict[str, Any]:
        """
        Periodic maintenance of the memory system.
        Called after every N turns or when approaching context limits.

        Actions:
        1. Prune episodic memories if over threshold
        2. Future: compress/summarize old episodic memories
        3. Future: consolidate semantic memories
        """
        stats: Dict[str, Any] = {"pruned": 0, "compressed": 0}

        # Prune old episodic memories
        pruned = self._store.prune_episodic_memories(
            session_id=session_id,
            max_entries=self._max_episodic_entries,
        )
        stats["pruned"] = pruned

        # Count current state
        stats["episodic_count"] = self._store.count_memories(
            session_id=session_id, memory_type="episodic"
        )
        stats["semantic_count"] = self._store.count_memories(
            session_id=session_id, memory_type="semantic"
        )
        stats["scratchpad_keys"] = len(self._scratchpad.list_keys())

        if pruned > 0:
            logger.info("UCM manage: pruned %d episodic memories", pruned)

        return stats

    # ── STATS ──────────────────────────────────────────────────────────
    def get_stats(self, *, session_id: str) -> Dict[str, Any]:
        """Return memory tier statistics for debugging/display."""
        return {
            "episodic_count": self._store.count_memories(
                session_id=session_id, memory_type="episodic"
            ),
            "semantic_count": self._store.count_memories(
                session_id=session_id, memory_type="semantic"
            ),
            "scratchpad_keys": self._scratchpad.list_keys(),
            "procedural_entries": len(self._store.get_procedural_memory()),
            "compression_threshold": self._compression_threshold,
            "max_episodic_entries": self._max_episodic_entries,
        }

    # ── SCRATCHPAD PASS-THROUGH ────────────────────────────────────────
    @property
    def scratchpad(self) -> ScratchpadManager:
        """Direct access to the scratchpad manager."""
        return self._scratchpad
