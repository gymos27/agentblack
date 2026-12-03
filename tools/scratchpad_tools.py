"""
AgentBlack Vnext — Scratchpad Tools
LLM-callable tools for the persistent scratchpad.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger("agent_black.tools.scratchpad")


class ScratchpadTools:
    """Scratchpad tools for the LLM to write/read intermediate state."""

    def __init__(self, scratchpad_manager) -> None:
        self._sp = scratchpad_manager

    def write_scratchpad(self, key: str, content: str) -> Dict[str, Any]:
        """Write or update a scratchpad entry."""
        try:
            self._sp.write(key, content)
            return {"success": True, "key": key, "message": f"Scratchpad entry '{key}' saved."}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def read_scratchpad(self, key: str = "") -> Dict[str, Any]:
        """Read a scratchpad entry by key, or all entries if key is empty."""
        try:
            if key:
                content = self._sp.read(key)
                if not content:
                    return {"success": True, "key": key, "content": "", "message": f"No entry found for '{key}'."}
                return {"success": True, "key": key, "content": content}
            else:
                content = self._sp.read()
                keys = self._sp.list_keys()
                return {"success": True, "keys": keys, "content": content}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def clear_scratchpad(self, key: str = "") -> Dict[str, Any]:
        """Clear a scratchpad entry by key, or all entries if key is empty."""
        try:
            if key:
                self._sp.clear(key)
                return {"success": True, "message": f"Scratchpad entry '{key}' cleared."}
            else:
                self._sp.clear()
                return {"success": True, "message": "Entire scratchpad cleared."}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def list_scratchpad(self) -> Dict[str, Any]:
        """List all scratchpad keys."""
        try:
            keys = self._sp.list_keys()
            return {"success": True, "keys": keys, "count": len(keys)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def get_function_declarations(self) -> List[Dict[str, Any]]:
        return [
            {
                "name": "write_scratchpad",
                "description": "Write or update a persistent scratchpad entry. Use this to save plans, notes, and intermediate state that you want to remember across turns.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "key": {"type": "STRING", "description": "Name/key for the scratchpad entry (e.g., 'plan', 'progress', 'notes')"},
                        "content": {"type": "STRING", "description": "Content to save"},
                    },
                    "required": ["key", "content"],
                },
            },
            {
                "name": "read_scratchpad",
                "description": "Read a scratchpad entry by key, or read all entries if key is empty.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "key": {"type": "STRING", "description": "Key to read (empty for all entries)"},
                    },
                    "required": [],
                },
            },
            {
                "name": "clear_scratchpad",
                "description": "Clear a scratchpad entry by key, or clear all entries if key is empty.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "key": {"type": "STRING", "description": "Key to clear (empty to clear all)"},
                    },
                    "required": [],
                },
            },
            {
                "name": "list_scratchpad",
                "description": "List all scratchpad entry keys.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {},
                    "required": [],
                },
            },
        ]
