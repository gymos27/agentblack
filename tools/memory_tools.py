"""
AgentBlack Vnext — Memory Tools
LLM-callable tools backed by the Ultimate Context Manager.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger("agent_black.tools.memory")


class MemoryTools:
    """UCM-backed memory tools for the LLM."""

    def __init__(self, ucm, session_id_fn) -> None:
        """
        Args:
            ucm: ContextController instance
            session_id_fn: Callable that returns the current session_id
        """
        self._ucm = ucm
        self._get_session_id = session_id_fn

    def remember_fact(self, content: str, category: str = "general") -> Dict[str, Any]:
        """Store a fact in semantic memory for future retrieval."""
        try:
            sid = self._get_session_id()
            mid = self._ucm.write_semantic_fact(
                session_id=sid,
                content=f"[{category}] {content}" if category != "general" else content,
            )
            return {"success": True, "memory_id": mid, "message": f"Fact remembered: {content[:100]}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def recall_facts(self, query: str, limit: int = 5) -> Dict[str, Any]:
        """Retrieve relevant facts from semantic memory."""
        try:
            sid = self._get_session_id()
            # Get embedding for query
            if self._ucm._embed_fn:
                embedding = self._ucm._embed_fn(query)
                results = self._ucm._store.search_memories(
                    session_id=sid,
                    query_embedding=embedding,
                    top_k=limit,
                )
                facts = [
                    {"content": r["content"], "relevance": round(r["similarity"], 3)}
                    for r in results
                    if r.get("similarity", 0) > 0.2
                ]
            else:
                # Fallback: return recent semantic memories
                rows = self._ucm._store.list_memories_by_type(
                    session_id=sid,
                    memory_type="semantic",
                    limit=limit,
                )
                facts = [{"content": r["content"], "relevance": 1.0} for r in rows]

            return {"success": True, "facts": facts, "count": len(facts)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def forget_fact(self, fact_id: str) -> Dict[str, Any]:
        """Remove a specific fact from memory."""
        try:
            self._ucm._store.delete_memory(fact_id)
            return {"success": True, "message": f"Fact {fact_id} forgotten."}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def update_user_profile(self, key: str, value: str) -> Dict[str, Any]:
        """Store a user profile entry (name, preferences, etc.)."""
        try:
            self._ucm.write_user_profile(key=key, value=value)
            return {"success": True, "message": f"Profile updated: {key} = {value}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def get_user_profile(self) -> Dict[str, Any]:
        """Retrieve all user profile entries."""
        try:
            profile = self._ucm.get_user_profile()
            return {"success": True, "profile": profile}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def get_function_declarations(self) -> List[Dict[str, Any]]:
        return [
            {
                "name": "remember_fact",
                "description": "Store an important fact in long-term memory for future recall. Use for user preferences, important information, or anything worth remembering.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "content": {"type": "STRING", "description": "The fact to remember"},
                        "category": {"type": "STRING", "description": "Category (e.g., 'user_info', 'preference', 'general')"},
                    },
                    "required": ["content"],
                },
            },
            {
                "name": "recall_facts",
                "description": "Retrieve relevant facts from long-term memory based on a query.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "query": {"type": "STRING", "description": "Search query to find relevant facts"},
                        "limit": {"type": "INTEGER", "description": "Max number of facts to return (default 5)"},
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "forget_fact",
                "description": "Remove a specific fact from memory by its ID.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "fact_id": {"type": "STRING", "description": "The memory ID to forget"},
                    },
                    "required": ["fact_id"],
                },
            },
            {
                "name": "update_user_profile",
                "description": "Store or update a user profile entry (name, preferences, location, etc.).",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "key": {"type": "STRING", "description": "Profile key (e.g., 'name', 'location', 'preference')"},
                        "value": {"type": "STRING", "description": "Value to store"},
                    },
                    "required": ["key", "value"],
                },
            },
            {
                "name": "get_user_profile",
                "description": "Retrieve all stored user profile information.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {},
                    "required": [],
                },
            },
        ]