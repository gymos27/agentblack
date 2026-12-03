"""
AgentBlack Vnext — Scratchpad Manager
File-based persistent scratchpad for intermediate state storage.
The LLM writes plans, notes, and intermediate results here.
Survives crashes and session boundaries.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger("agent_black.runtime.scratchpad")


class ScratchpadManager:
    """
    File-based scratchpad using Markdown sections as key-value pairs.

    Format on disk (data/scratchpad.md):
        ## key_name
        content goes here
        multi-line is fine

        ## another_key
        more content

    Thread-safe for single-process use (file I/O is atomic enough for our needs).
    """

    def __init__(self, *, path: str | Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._path.exists():
            self._path.write_text("", encoding="utf-8")
        logger.info("Scratchpad initialized at %s", self._path)

    # ── Write ──────────────────────────────────────────────────────────
    def write(self, key: str, content: str) -> None:
        """Write or overwrite a scratchpad entry by key."""
        key = self._normalize_key(key)
        entries = self._load()
        entries[key] = content.strip()
        self._save(entries)
        logger.debug("Scratchpad write: %s (%d chars)", key, len(content))

    # ── Read ───────────────────────────────────────────────────────────
    def read(self, key: Optional[str] = None) -> str:
        """
        Read a single key's content, or the entire scratchpad if key is None.
        Returns empty string if key not found.
        """
        entries = self._load()
        if key is None:
            return self._render(entries)
        key = self._normalize_key(key)
        return entries.get(key, "")

    # ── List ───────────────────────────────────────────────────────────
    def list_keys(self) -> List[str]:
        """Return all scratchpad keys."""
        return list(self._load().keys())

    # ── Clear ──────────────────────────────────────────────────────────
    def clear(self, key: Optional[str] = None) -> None:
        """Clear a single key, or the entire scratchpad if key is None."""
        if key is None:
            self._path.write_text("", encoding="utf-8")
            logger.info("Scratchpad cleared entirely")
            return
        entries = self._load()
        key = self._normalize_key(key)
        if key in entries:
            del entries[key]
            self._save(entries)
            logger.debug("Scratchpad cleared key: %s", key)

    # ── Snapshot (for context injection) ───────────────────────────────
    def snapshot(self) -> str:
        """
        Return a compact representation of the scratchpad for injection
        into the LLM context window. Returns empty string if scratchpad is empty.
        """
        entries = self._load()
        if not entries:
            return ""
        lines = ["[SCRATCHPAD]"]
        for k, v in entries.items():
            # Truncate very long values for context budget
            display = v if len(v) <= 6000 else v[:5997] + "..."
            lines.append(f"## {k}\n{display}")
        lines.append("[/SCRATCHPAD]")
        return "\n\n".join(lines)

    # ── Internal Helpers ───────────────────────────────────────────────
    @staticmethod
    def _normalize_key(key: str) -> str:
        """Normalize key to lowercase with underscores."""
        return re.sub(r"[^a-z0-9_]", "_", key.strip().lower()).strip("_")

    def _load(self) -> Dict[str, str]:
        """Parse the markdown file into a dict of key → content."""
        try:
            raw = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}

        entries: Dict[str, str] = {}
        current_key: Optional[str] = None
        current_lines: List[str] = []

        for line in raw.split("\n"):
            header_match = re.match(r"^##\s+(.+)$", line)
            if header_match:
                # Save previous section
                if current_key is not None:
                    entries[current_key] = "\n".join(current_lines).strip()
                current_key = self._normalize_key(header_match.group(1))
                current_lines = []
            elif current_key is not None:
                current_lines.append(line)

        # Save last section
        if current_key is not None:
            entries[current_key] = "\n".join(current_lines).strip()

        return entries

    def _save(self, entries: Dict[str, str]) -> None:
        """Render entries back to markdown and write to disk."""
        self._path.write_text(self._render(entries), encoding="utf-8")

    @staticmethod
    def _render(entries: Dict[str, str]) -> str:
        """Render dict to markdown."""
        if not entries:
            return ""
        parts = []
        for k, v in entries.items():
            parts.append(f"## {k}\n{v}")
        return "\n\n".join(parts) + "\n"
