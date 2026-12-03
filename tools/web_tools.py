"""
Web Tools - Modern search functionality for AgentBlack (vNext)

Modes:
  rapid    — Single direct grounded search via Google Search API (fast, low token cost)
  detailed — Full multi-step LangGraph research pipeline: query generation →
             parallel web searches → reflection → knowledge-gap fill → synthesis.
             Previously this mode existed but was wired to just re-call rapid.
             It is now correctly wired to the research_agent graph.
"""
import logging
import asyncio
import threading
from typing import Dict, Any, List

from tools.fast_search.async_search_engine import run_search_async
from tools.fast_search.configuration import Configuration as FastSearchConfig

logger = logging.getLogger("agent_black.tools.web")


def _run_async_safely(coro):
    """
    Run an async coroutine safely from any thread context.

    Python 3.10+ deprecates asyncio.get_event_loop() in non-async contexts
    and raises RuntimeError in 3.12+. This helper always creates a fresh
    event loop in a dedicated daemon thread so we never interfere with any
    running loop in the calling thread.
    """
    result_holder: Dict[str, Any] = {}

    def _thread_target():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            result_holder["value"] = loop.run_until_complete(coro)
        except Exception as exc:
            result_holder["error"] = exc
        finally:
            try:
                loop.close()
            except Exception:
                pass

    t = threading.Thread(target=_thread_target, daemon=True)
    t.start()
    t.join()

    if "error" in result_holder:
        raise result_holder["error"]
    return result_holder.get("value")


class HybridWebTools:
    """
    Provides two search modes to the agent:

    - rapid   : Single-call grounded Google Search. Fast and cheap.
                Used for factual lookups, current events, quick answers.

    - detailed: Full LangGraph research pipeline (research_agent).
                Generates multiple targeted queries, runs them in parallel,
                reflects on gaps, and synthesises a final answer.
                Used for in-depth research tasks.
    """

    def __init__(self, config: Dict[str, Any], llm: Any):
        self.config = config
        self.llm = llm
        # Lazy-load the research graph so startup is fast even if
        # langgraph/langchain are not needed for every run.
        self._research_graph = None
        self._research_graph_lock = threading.Lock()

    # ── Public search entry point (called by the ToolBus) ──────────────

    def search(self, query: str, mode: str = "rapid") -> str:
        """
        Primary search method invoked by the LLM via the ToolBus.

        Args:
            query: The search query string.
            mode:  "rapid" (default) or "detailed".
        """
        logger.info("web_search | mode=%s | query=%s", mode, query[:120])

        if mode == "detailed":
            return self._detailed(query)
        else:
            return self._rapid(query)

    # ── Rapid mode ─────────────────────────────────────────────────────

    def _rapid(self, query: str) -> str:
        """
        Single grounded Google Search call. Returns synthesised answer + sources.
        Uses _run_async_safely so it works correctly from any thread.
        """
        try:
            results = _run_async_safely(run_search_async(query, FastSearchConfig()))
            if results and results.get("results"):
                main = results["results"][0]
                content = main.get("content", "No content.")
                sources = main.get("sources", [])
                if sources:
                    source_lines = "\n".join(f"- {s}" for s in sources if s)
                    content += f"\n\nSources:\n{source_lines}"
                return content
            return "No results found."
        except Exception as e:
            logger.warning("rapid search failed: %s", e)
            return f"Search error: {e}"

    # ── Detailed mode ───────────────────────────────────────────────────

    def _detailed(self, query: str) -> str:
        """
        Full multi-step research pipeline via the research_agent LangGraph graph.

        Pipeline (inside the graph):
          1. generate_query   — LLM generates N focused sub-queries
          2. web_research     — Parallel Google Search for each sub-query
          3. reflection       — LLM identifies knowledge gaps
          4. evaluate_research— Decides if more loops needed (max 3 loops)
          5. finalize_answer  — LLM synthesises all gathered data into a final answer

        Falls back to rapid search if the graph fails for any reason.
        """
        print(f"  \033[35m[DeepResearch] Starting multi-step research pipeline for: {query[:100]}\033[0m")

        try:
            graph = self._get_research_graph()
            result = self._run_research_graph(graph, query)
            return result
        except Exception as e:
            logger.warning("detailed research pipeline failed (%s) — falling back to rapid", e)
            print(f"  \033[38;5;214m[DeepResearch] Pipeline failed ({e}). Falling back to rapid search.\033[0m")
            return self._rapid(query)

    def _get_research_graph(self):
        """
        Lazy-loads and caches the compiled LangGraph research graph.
        Thread-safe via a lock so parallel tool calls don't double-init.
        """
        if self._research_graph is not None:
            return self._research_graph
        with self._research_graph_lock:
            if self._research_graph is None:
                from tools.research_agent.graph import create_graph_for_direct_use
                self._research_graph = create_graph_for_direct_use()
                logger.info("Research graph compiled and cached.")
        return self._research_graph

    def _run_research_graph(self, graph, query: str) -> str:
        """
        Invokes the compiled LangGraph research graph synchronously.

        The graph is synchronous (LangGraph runs its own threading internally),
        so we invoke it directly without asyncio.
        """
        from langchain_core.messages import HumanMessage

        initial_state = {
            "messages": [HumanMessage(content=query)],
            "initial_search_query_count": 5,
        }

        print(f"  \033[35m[DeepResearch] Running research graph (up to 3 reflection loops)...\033[0m")

        final_state = graph.invoke(initial_state)

        # Extract the final synthesised answer from the last AI message
        messages = final_state.get("messages", [])
        answer = ""
        for msg in reversed(messages):
            content = getattr(msg, "content", None)
            if content and isinstance(content, str) and content.strip():
                # Skip the original human question
                if content.strip() != query.strip():
                    answer = content.strip()
                    break

        if not answer:
            # Fallback: join all web research results
            results = final_state.get("web_research_result", [])
            answer = "\n\n---\n\n".join(results) if results else "No detailed results found."

        # Append gathered sources if any
        sources = final_state.get("sources_gathered", [])
        if sources:
            unique_sources = []
            seen = set()
            for s in sources:
                url = s.get("url", s.get("value", ""))
                if url and url not in seen:
                    seen.add(url)
                    title = s.get("title", url)
                    unique_sources.append(f"- [{title}]({url})")
            if unique_sources:
                answer += "\n\n**Sources:**\n" + "\n".join(unique_sources[:20])

        loops = final_state.get("research_loop_count", 1)
        print(f"  \033[32m[DeepResearch] Complete — {loops} reflection loop(s), {len(sources)} sources gathered.\033[0m")

        return answer

    # ── Function declarations for the ToolBus / LLM ────────────────────

    def get_function_declarations(self) -> List[Dict[str, Any]]:
        return [{
            "name": "web_search",
            "description": (
                "Search the web for real-time information. "
                "Use 'rapid' for quick factual lookups and current events. "
                "Use 'detailed' for in-depth research that requires multiple searches, "
                "cross-referencing sources, and synthesis — e.g., investment analysis, "
                "technical deep-dives, comprehensive market research."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "query": {
                        "type": "STRING",
                        "description": "The search query or research topic."
                    },
                    "mode": {
                        "type": "STRING",
                        "enum": ["rapid", "detailed"],
                        "description": (
                            "rapid: single fast search. "
                            "detailed: full multi-step research pipeline with reflection."
                        )
                    }
                },
                "required": ["query"]
            }
        }]
