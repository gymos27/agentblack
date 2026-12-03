from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

from runtime.state_store import SessionRow, StateStore

logger = logging.getLogger("agent_black.runtime.session_manager")


@dataclass(frozen=True)
class SessionHandle:
    session_id: str
    goal: str
    status: str


class SessionManager:
    def __init__(self, *, base_path: Path) -> None:
        self.base_path = base_path
        self.run_path = base_path / "runs"
        self.run_path.mkdir(parents=True, exist_ok=True)
        self.store = StateStore(db_path=self.run_path / "agentblack.sqlite3")

    def close(self) -> None:
        self.store.close()

    def create(self, *, goal: str, meta: Optional[Dict[str, Any]] = None) -> SessionHandle:
        row = self.store.create_session(goal=goal, meta=meta)
        return SessionHandle(session_id=row.session_id, goal=row.goal, status=row.status)

    def get(self, session_id: str) -> SessionHandle:
        row = self.store.get_session(session_id)
        return SessionHandle(session_id=row.session_id, goal=row.goal, status=row.status)

    def cancel(self, session_id: str) -> None:
        self.store.set_session_status(session_id, "cancelled")

    def pause(self, session_id: str) -> None:
        self.store.set_session_status(session_id, "paused")

    def resume(self, session_id: str) -> None:
        self.store.set_session_status(session_id, "running")

