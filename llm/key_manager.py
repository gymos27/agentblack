"""
AgentBlack Vnext — Shared API Key Manager

Per-model key rotation with exhaustion tracking.
Google quotas are per-key-per-model, so exhausting gemini-3.5-flash on KEY_1
should NOT prevent gemini-2.5-flash from still using KEY_1.

Status file format (data/api_keys_status.json):
{
    "AIzaSy...abc::models/gemini-3.5-flash-preview": "2026-04-27T06:00:00Z",
    "AIzaSy...xyz::gemini-2.5-flash": "2026-04-27T08:00:00Z"
}
"""

from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime, timezone
from typing import List, Optional, Tuple
from zoneinfo import ZoneInfo

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

logger = logging.getLogger("agent_black.llm.key_manager")

# Singleton lock
_lock = threading.Lock()
_instance: Optional["KeyManager"] = None


def get_key_manager() -> "KeyManager":
    """Get or create the singleton KeyManager instance."""
    global _instance
    if _instance is None:
        with _lock:
            if _instance is None:
                _instance = KeyManager()
    return _instance


class KeyManager:
    """
    Per-model API key rotation with exhaustion tracking.

    - Loads all GOOGLE_API_KEY_1 through GOOGLE_API_KEY_10 from environment
    - Tracks exhaustion per key+model pair in data/api_keys_status.json
    - Pacific TZ-aware daily reset (matches Google's billing cycle)
    """

    STATUS_FILE = "data/api_keys_status.json"
    PT_ZONE = ZoneInfo("America/Los_Angeles")

    def __init__(self) -> None:
        self._keys: List[str] = []
        self._file_lock = threading.Lock()

        # Load all available keys
        # First check for a base GOOGLE_API_KEY
        base_key = os.environ.get("GOOGLE_API_KEY")
        if base_key:
            self._keys.append(base_key)

        # Then load numbered keys GOOGLE_API_KEY_1 through GOOGLE_API_KEY_10
        for i in range(1, 11):
            key = os.environ.get(f"GOOGLE_API_KEY_{i}")
            if key and key not in self._keys:
                self._keys.append(key)

        if not self._keys:
            raise ValueError(
                "No Google API keys found. Set GOOGLE_API_KEY or GOOGLE_API_KEY_1..10"
            )

        logger.info(f"[KeyManager] Loaded {len(self._keys)} API key(s)")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_active_key(self, model: str) -> str:
        """
        Get the best available API key for a specific model.

        Checks the status file for key+model exhaustion. Returns the first
        key whose quota for THIS model hasn't been hit today (Pacific TZ).
        """
        status = self._load_status()
        now_pt = datetime.now(timezone.utc).astimezone(self.PT_ZONE)

        for key in self._keys:
            status_key = self._make_status_key(key, model)

            if status_key not in status:
                return key  # Never exhausted for this model

            # Check if the exhaustion was on a previous calendar day (Pacific)
            exhausted_iso = status[status_key]
            try:
                exhausted_utc = datetime.fromisoformat(exhausted_iso)
                exhausted_pt = exhausted_utc.astimezone(self.PT_ZONE)

                if exhausted_pt.date() != now_pt.date():
                    return key  # Quota has reset (new day in Pacific)
            except Exception:
                return key  # Corrupted timestamp, assume available

        # All keys exhausted for this model — fall back to first key
        logger.warning(
            f"[KeyManager] All {len(self._keys)} keys exhausted for model '{model}'. "
            f"Falling back to first key."
        )
        return self._keys[0]

    def mark_key_expired(self, key: str, model: str) -> None:
        """
        Mark a key as exhausted for a SPECIFIC model only.

        Other models on the same key remain unaffected.
        """
        with self._file_lock:
            status = self._load_status()
            status_key = self._make_status_key(key, model)
            status[status_key] = datetime.now(timezone.utc).isoformat()
            self._save_status(status)

        key_suffix = f"...{key[-4:]}" if len(key) >= 4 else key
        logger.warning(
            f"[KeyManager] Marked key {key_suffix} as exhausted for model '{model}'"
        )
        print(
            f"  \033[38;5;214m[KeyManager] Key ...{key[-4:]} exhausted for {model}. "
            f"Will use next available key.\033[0m"
        )

    def get_next_key(self, current_key: str, model: str) -> str:
        """
        Get the next available key after the current one for a specific model.

        Marks the current key as expired for the model, then returns the best
        available key.
        """
        self.mark_key_expired(current_key, model)
        return self.get_active_key(model)

    def is_all_exhausted(self, model: str) -> bool:
        """
        Returns True if ALL loaded keys have been marked as exhausted for the
        given model on today's date (Pacific TZ).

        This is the signal used by GeminiClient to trigger the brain model
        fallback (e.g. gemini-3.5-flash → gemini-3-flash-preview).
        """
        if not self._keys:
            return True

        status = self._load_status()
        now_pt = datetime.now(timezone.utc).astimezone(self.PT_ZONE)

        for key in self._keys:
            status_key = self._make_status_key(key, model)

            if status_key not in status:
                return False  # This key was never exhausted — not all gone

            try:
                exhausted_utc = datetime.fromisoformat(status[status_key])
                exhausted_pt = exhausted_utc.astimezone(self.PT_ZONE)
                if exhausted_pt.date() != now_pt.date():
                    return False  # Reset today — quota is available again
            except Exception:
                return False  # Corrupted timestamp — assume available

        # Every key in the pool is exhausted today for this model
        logger.warning(
            "[KeyManager] is_all_exhausted=True for model '%s' (%d keys checked)",
            model,
            len(self._keys),
        )
        return True

    def get_all_keys(self) -> List[str]:
        """Return all available API keys."""
        return list(self._keys)

    def get_genai_client(self, model: str):
        """
        Create and return a configured google.genai Client for the given model.

        Returns: (Client, active_key)
        """
        from google.genai import Client

        key = self.get_active_key(model)
        return Client(api_key=key), key

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _make_status_key(api_key: str, model: str) -> str:
        """Create a composite key for the status file: api_key::model"""
        return f"{api_key}::{model}"

    def _load_status(self) -> dict:
        """Load the status file. Returns empty dict if missing/corrupt."""
        if not os.path.exists(self.STATUS_FILE):
            return {}
        try:
            with open(self.STATUS_FILE, "r") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_status(self, status: dict) -> None:
        """Write the status file atomically."""
        os.makedirs(os.path.dirname(self.STATUS_FILE), exist_ok=True)
        with open(self.STATUS_FILE, "w") as f:
            json.dump(status, f, indent=2)
