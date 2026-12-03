from __future__ import annotations

import inspect
import json
import logging
import math
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from functools import wraps
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("agent_black.runtime.state_store")


def make_thread_safe(cls):
    for name, method in inspect.getmembers(cls, predicate=inspect.isfunction):
        if name.startswith("__"):
            continue
        
        def make_wrapper(m):
            @wraps(m)
            def wrapper(self, *args, **kwargs):
                with self._lock:
                    return m(self, *args, **kwargs)
            return wrapper
            
        setattr(cls, name, make_wrapper(method))
    return cls


def _utc_now_s() -> float:
    return time.time()


def _json_dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _json_loads(s: str) -> Any:
    return json.loads(s) if s else None


@dataclass(frozen=True)
class SessionRow:
    session_id: str
    goal: str
    status: str
    created_at: float
    updated_at: float
    last_heartbeat_at: Optional[float]
    meta: Dict[str, Any]


@make_thread_safe
class StateStore:
    """
    SQLite-first durable store for sessions, tasks, events, tool calls, checkpoints and approvals.
    Designed to support crash-safe resume for long-running runs.
    """

    def __init__(self, *, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        with self._lock:
            self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA synchronous=NORMAL;")
            self._migrate()

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass

    def _migrate(self) -> None:
        cur = self._conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                goal TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                last_heartbeat_at REAL,
                meta_json TEXT NOT NULL
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                task_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                title TEXT NOT NULL,
                details TEXT NOT NULL,
                risk TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                result_json TEXT,
                FOREIGN KEY(session_id) REFERENCES sessions(session_id)
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                event_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                type TEXT NOT NULL,
                created_at REAL NOT NULL,
                payload_json TEXT NOT NULL,
                FOREIGN KEY(session_id) REFERENCES sessions(session_id)
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS tool_calls (
                tool_call_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                task_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                args_json TEXT NOT NULL,
                started_at REAL NOT NULL,
                finished_at REAL,
                status TEXT NOT NULL,
                output_json TEXT,
                FOREIGN KEY(session_id) REFERENCES sessions(session_id),
                FOREIGN KEY(task_id) REFERENCES tasks(task_id)
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS checkpoints (
                checkpoint_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                created_at REAL NOT NULL,
                state_json TEXT NOT NULL,
                FOREIGN KEY(session_id) REFERENCES sessions(session_id)
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS approvals (
                approval_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                task_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                requested_at REAL NOT NULL,
                decided_at REAL,
                status TEXT NOT NULL,
                request_json TEXT NOT NULL,
                decision_json TEXT,
                FOREIGN KEY(session_id) REFERENCES sessions(session_id),
                FOREIGN KEY(task_id) REFERENCES tasks(task_id)
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS task_edges (
                edge_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                parent_task_id TEXT NOT NULL,
                child_task_id TEXT NOT NULL,
                edge_type TEXT NOT NULL,
                meta_json TEXT,
                created_at REAL NOT NULL,
                FOREIGN KEY(session_id) REFERENCES sessions(session_id),
                FOREIGN KEY(parent_task_id) REFERENCES tasks(task_id),
                FOREIGN KEY(child_task_id) REFERENCES tasks(task_id)
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS artifacts (
                artifact_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                task_id TEXT,
                kind TEXT NOT NULL,
                uri TEXT,
                content_json TEXT,
                created_at REAL NOT NULL,
                FOREIGN KEY(session_id) REFERENCES sessions(session_id),
                FOREIGN KEY(task_id) REFERENCES tasks(task_id)
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS memories (
                memory_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                task_id TEXT,
                memory_type TEXT NOT NULL,
                content TEXT NOT NULL,
                embedding_json TEXT,
                score REAL DEFAULT 0,
                created_at REAL NOT NULL,
                FOREIGN KEY(session_id) REFERENCES sessions(session_id),
                FOREIGN KEY(task_id) REFERENCES tasks(task_id)
            );
            """
        )
        # --- Vnext UCM tables ---
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS scratchpad (
                key TEXT PRIMARY KEY,
                content TEXT NOT NULL,
                session_id TEXT,
                updated_at REAL NOT NULL
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS procedural_memory (
                name TEXT PRIMARY KEY,
                content TEXT NOT NULL,
                updated_at REAL NOT NULL
            );
            """
        )
        # --- Indexes for UCM performance ---
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_memories_session_type ON memories(session_id, memory_type);"
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_memories_created ON memories(session_id, created_at);"
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id, created_at);"
        )
        self._conn.commit()

    # --- sessions ---
    def create_session(self, *, goal: str, meta: Optional[Dict[str, Any]] = None) -> SessionRow:
        sid = str(uuid.uuid4())
        now = _utc_now_s()
        meta = meta or {}
        self._conn.execute(
            "INSERT INTO sessions(session_id,goal,status,created_at,updated_at,last_heartbeat_at,meta_json) VALUES(?,?,?,?,?,?,?)",
            (sid, goal, "running", now, now, None, _json_dumps(meta)),
        )
        self._conn.commit()
        self.add_event(session_id=sid, type="session_started", payload={"goal": goal})
        return self.get_session(sid)

    def get_session(self, session_id: str) -> SessionRow:
        row = self._conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if not row:
            raise KeyError(f"Unknown session_id: {session_id}")
        return SessionRow(
            session_id=row["session_id"],
            goal=row["goal"],
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            last_heartbeat_at=row["last_heartbeat_at"],
            meta=_json_loads(row["meta_json"]) or {},
        )

    def set_session_status(self, session_id: str, status: str) -> None:
        now = _utc_now_s()
        self._conn.execute(
            "UPDATE sessions SET status = ?, updated_at = ? WHERE session_id = ?",
            (status, now, session_id),
        )
        self._conn.commit()
        self.add_event(session_id=session_id, type="session_status_changed", payload={"status": status})

    def heartbeat(self, session_id: str) -> None:
        now = _utc_now_s()
        self._conn.execute(
            "UPDATE sessions SET last_heartbeat_at = ?, updated_at = ? WHERE session_id = ?",
            (now, now, session_id),
        )
        self._conn.commit()

    # --- tasks ---
    def add_task(
        self,
        *,
        session_id: str,
        title: str,
        details: str,
        risk: str = "low",
        parent_task_id: Optional[str] = None,
    ) -> str:
        tid = str(uuid.uuid4())
        now = _utc_now_s()
        self._conn.execute(
            "INSERT INTO tasks(task_id,session_id,title,details,risk,status,created_at,updated_at,result_json) VALUES(?,?,?,?,?,?,?,?,?)",
            (tid, session_id, title, details, risk, "pending", now, now, None),
        )
        self._conn.commit()
        self.add_event(session_id=session_id, type="task_created", payload={"task_id": tid, "title": title, "risk": risk})
        if parent_task_id:
            self.add_task_edge(
                session_id=session_id,
                parent_task_id=parent_task_id,
                child_task_id=tid,
                edge_type="depends_on",
                meta={"reason": "planner_sequence"},
            )
        return tid

    def list_tasks(self, session_id: str) -> List[sqlite3.Row]:
        return list(
            self._conn.execute(
                "SELECT * FROM tasks WHERE session_id = ? ORDER BY created_at ASC",
                (session_id,),
            ).fetchall()
        )

    def get_next_ready_task(self, session_id: str) -> Optional[sqlite3.Row]:
        """
        Returns the next runnable task:
        - status pending/in_progress/needs_approval
        - all dependency parents are completed
        """
        return self._conn.execute(
            """
            SELECT t.*
            FROM tasks t
            WHERE t.session_id = ?
              AND t.status IN ('pending','in_progress','needs_approval')
              AND NOT EXISTS (
                  SELECT 1
                  FROM task_edges e
                  JOIN tasks p ON p.task_id = e.parent_task_id
                  WHERE e.child_task_id = t.task_id
                    AND e.edge_type = 'depends_on'
                    AND p.status != 'completed'
              )
            ORDER BY
              CASE t.status WHEN 'in_progress' THEN 0 WHEN 'needs_approval' THEN 1 ELSE 2 END,
              t.created_at ASC
            LIMIT 1
            """,
            (session_id,),
        ).fetchone()

    def set_task_status(self, task_id: str, status: str) -> None:
        now = _utc_now_s()
        self._conn.execute(
            "UPDATE tasks SET status = ?, updated_at = ? WHERE task_id = ?",
            (status, now, task_id),
        )
        self._conn.commit()

    def set_task_result(self, task_id: str, result: Dict[str, Any]) -> None:
        now = _utc_now_s()
        self._conn.execute(
            "UPDATE tasks SET result_json = ?, updated_at = ? WHERE task_id = ?",
            (_json_dumps(result), now, task_id),
        )
        self._conn.commit()

    # --- events ---
    def add_event(self, *, session_id: str, type: str, payload: Dict[str, Any]) -> str:
        eid = str(uuid.uuid4())
        now = _utc_now_s()
        self._conn.execute(
            "INSERT INTO events(event_id,session_id,type,created_at,payload_json) VALUES(?,?,?,?,?)",
            (eid, session_id, type, now, _json_dumps(payload)),
        )
        self._conn.commit()
        return eid

    def list_events(self, session_id: str, limit: int = 50) -> List[sqlite3.Row]:
        return list(
            self._conn.execute(
                "SELECT * FROM events WHERE session_id = ? ORDER BY created_at DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        )

    # --- tool calls ---
    def start_tool_call(self, *, session_id: str, task_id: str, tool_name: str, args: Dict[str, Any]) -> str:
        tcid = str(uuid.uuid4())
        now = _utc_now_s()
        self._conn.execute(
            "INSERT INTO tool_calls(tool_call_id,session_id,task_id,tool_name,args_json,started_at,finished_at,status,output_json) VALUES(?,?,?,?,?,?,?,?,?)",
            (tcid, session_id, task_id, tool_name, _json_dumps(args), now, None, "running", None),
        )
        self._conn.commit()
        return tcid

    def finish_tool_call(self, *, tool_call_id: str, status: str, output: Any) -> None:
        now = _utc_now_s()
        self._conn.execute(
            "UPDATE tool_calls SET finished_at = ?, status = ?, output_json = ? WHERE tool_call_id = ?",
            (now, status, _json_dumps(output), tool_call_id),
        )
        self._conn.commit()

    def list_tool_calls(self, *, session_id: str, task_id: str) -> List[sqlite3.Row]:
        return list(
            self._conn.execute(
                "SELECT * FROM tool_calls WHERE session_id = ? AND task_id = ? ORDER BY started_at ASC",
                (session_id, task_id),
            ).fetchall()
        )

    # --- task graph ---
    def add_task_edge(
        self,
        *,
        session_id: str,
        parent_task_id: str,
        child_task_id: str,
        edge_type: str = "depends_on",
        meta: Optional[Dict[str, Any]] = None,
    ) -> str:
        eid = str(uuid.uuid4())
        now = _utc_now_s()
        self._conn.execute(
            "INSERT INTO task_edges(edge_id,session_id,parent_task_id,child_task_id,edge_type,meta_json,created_at) VALUES(?,?,?,?,?,?,?)",
            (eid, session_id, parent_task_id, child_task_id, edge_type, _json_dumps(meta or {}), now),
        )
        self._conn.commit()
        return eid

    def list_task_edges(self, session_id: str) -> List[sqlite3.Row]:
        return list(
            self._conn.execute(
                "SELECT * FROM task_edges WHERE session_id = ? ORDER BY created_at ASC",
                (session_id,),
            ).fetchall()
        )

    # --- checkpoints ---
    def add_checkpoint(self, *, session_id: str, state: Dict[str, Any]) -> str:
        cid = str(uuid.uuid4())
        now = _utc_now_s()
        self._conn.execute(
            "INSERT INTO checkpoints(checkpoint_id,session_id,created_at,state_json) VALUES(?,?,?,?)",
            (cid, session_id, now, _json_dumps(state)),
        )
        self._conn.commit()
        return cid

    def get_latest_checkpoint(self, session_id: str) -> Optional[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM checkpoints WHERE session_id = ? ORDER BY created_at DESC LIMIT 1",
            (session_id,),
        ).fetchone()

    # --- artifacts ---
    def add_artifact(
        self,
        *,
        session_id: str,
        kind: str,
        task_id: Optional[str] = None,
        uri: Optional[str] = None,
        content: Optional[Dict[str, Any]] = None,
    ) -> str:
        aid = str(uuid.uuid4())
        now = _utc_now_s()
        self._conn.execute(
            "INSERT INTO artifacts(artifact_id,session_id,task_id,kind,uri,content_json,created_at) VALUES(?,?,?,?,?,?,?)",
            (aid, session_id, task_id, kind, uri, _json_dumps(content or {}), now),
        )
        self._conn.commit()
        return aid

    # --- memories (vector-ready) ---
    def add_memory(
        self,
        *,
        session_id: str,
        memory_type: str,
        content: str,
        task_id: Optional[str] = None,
        embedding: Optional[List[float]] = None,
        score: float = 0.0,
    ) -> str:
        mid = str(uuid.uuid4())
        now = _utc_now_s()
        emb_json = _json_dumps(embedding) if embedding else None
        self._conn.execute(
            "INSERT INTO memories(memory_id,session_id,task_id,memory_type,content,embedding_json,score,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (mid, session_id, task_id, memory_type, content, emb_json, score, now),
        )
        self._conn.commit()
        return mid

    def search_memories(
        self,
        *,
        session_id: str,
        query_embedding: List[float],
        top_k: int = 5,
    ) -> List[Dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT memory_id,task_id,memory_type,content,embedding_json,score,created_at FROM memories WHERE session_id = ? AND embedding_json IS NOT NULL",
            (session_id,),
        ).fetchall()
        scored: List[Dict[str, Any]] = []
        for r in rows:
            try:
                emb = _json_loads(r["embedding_json"])
                if not isinstance(emb, list):
                    continue
                sim = _cosine_similarity(query_embedding, emb)
            except Exception:
                continue
            scored.append(
                {
                    "memory_id": r["memory_id"],
                    "task_id": r["task_id"],
                    "memory_type": r["memory_type"],
                    "content": r["content"],
                    "similarity": sim,
                    "created_at": r["created_at"],
                }
            )
        scored.sort(key=lambda x: x["similarity"], reverse=True)
        return scored[:top_k]

    # --- approvals ---
    def request_approval(self, *, session_id: str, task_id: str, kind: str, request: Dict[str, Any]) -> str:
        aid = str(uuid.uuid4())
        now = _utc_now_s()
        self._conn.execute(
            "INSERT INTO approvals(approval_id,session_id,task_id,kind,requested_at,decided_at,status,request_json,decision_json) VALUES(?,?,?,?,?,?,?,?,?)",
            (aid, session_id, task_id, kind, now, None, "requested", _json_dumps(request), None),
        )
        self._conn.commit()
        self.add_event(session_id=session_id, type="human_approval_required", payload={"approval_id": aid, "kind": kind, "task_id": task_id})
        return aid

    def decide_approval(self, *, approval_id: str, status: str, decision: Optional[Dict[str, Any]] = None) -> None:
        now = _utc_now_s()
        self._conn.execute(
            "UPDATE approvals SET decided_at = ?, status = ?, decision_json = ? WHERE approval_id = ?",
            (now, status, _json_dumps(decision or {}), approval_id),
        )
        self._conn.commit()

    def get_open_approval_for_task(self, *, session_id: str, task_id: str) -> Optional[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM approvals WHERE session_id = ? AND task_id = ? AND status = 'requested' ORDER BY requested_at DESC LIMIT 1",
            (session_id, task_id),
        ).fetchone()

    # --- UCM: episodic memory helpers ---
    def list_memories_by_type(
        self,
        *,
        session_id: str,
        memory_type: str,
        limit: int = 100,
        order: str = "DESC",
    ) -> List[sqlite3.Row]:
        """List memories of a given type for a session, ordered by creation time."""
        return list(
            self._conn.execute(
                f"SELECT * FROM memories WHERE session_id = ? AND memory_type = ? ORDER BY created_at {order} LIMIT ?",
                (session_id, memory_type, limit),
            ).fetchall()
        )

    def count_memories(self, *, session_id: str, memory_type: Optional[str] = None) -> int:
        """Count memories for a session, optionally filtered by type."""
        if memory_type:
            row = self._conn.execute(
                "SELECT COUNT(*) as cnt FROM memories WHERE session_id = ? AND memory_type = ?",
                (session_id, memory_type),
            ).fetchone()
        else:
            row = self._conn.execute(
                "SELECT COUNT(*) as cnt FROM memories WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        return row["cnt"] if row else 0

    def delete_memory(self, memory_id: str) -> None:
        """Delete a single memory by ID."""
        self._conn.execute("DELETE FROM memories WHERE memory_id = ?", (memory_id,))
        self._conn.commit()

    def prune_episodic_memories(
        self, *, session_id: str, max_entries: int, memory_type: str = "episodic"
    ) -> int:
        """
        Prune oldest episodic memories beyond max_entries for a session.
        Returns number of rows deleted.
        """
        count = self.count_memories(session_id=session_id, memory_type=memory_type)
        if count <= max_entries:
            return 0
        to_delete = count - max_entries
        rows = self._conn.execute(
            "SELECT memory_id FROM memories WHERE session_id = ? AND memory_type = ? ORDER BY created_at ASC LIMIT ?",
            (session_id, memory_type, to_delete),
        ).fetchall()
        ids = [r["memory_id"] for r in rows]
        if ids:
            placeholders = ",".join("?" * len(ids))
            self._conn.execute(f"DELETE FROM memories WHERE memory_id IN ({placeholders})", ids)
            self._conn.commit()
        logger.info("Pruned %d episodic memories for session %s", len(ids), session_id)
        return len(ids)

    def get_recent_memories(
        self, *, session_id: str, limit: int = 20
    ) -> List[sqlite3.Row]:
        """Get the most recent memories across all types for a session."""
        return list(
            self._conn.execute(
                "SELECT * FROM memories WHERE session_id = ? ORDER BY created_at DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        )

    # --- UCM: scratchpad DB backup ---
    def upsert_scratchpad_entry(self, *, key: str, content: str, session_id: Optional[str] = None) -> None:
        """Upsert a scratchpad entry into the DB (backup for file-based scratchpad)."""
        now = _utc_now_s()
        self._conn.execute(
            "INSERT INTO scratchpad(key, content, session_id, updated_at) VALUES(?, ?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET content = ?, session_id = ?, updated_at = ?",
            (key, content, session_id, now, content, session_id, now),
        )
        self._conn.commit()

    def get_scratchpad_entries(self) -> List[sqlite3.Row]:
        """Get all scratchpad entries from DB."""
        return list(
            self._conn.execute("SELECT * FROM scratchpad ORDER BY updated_at DESC").fetchall()
        )

    # --- UCM: procedural memory ---
    def upsert_procedural_memory(self, *, name: str, content: str) -> None:
        """Upsert a procedural memory entry (persona, behavior rules, etc.)."""
        now = _utc_now_s()
        self._conn.execute(
            "INSERT INTO procedural_memory(name, content, updated_at) VALUES(?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET content = ?, updated_at = ?",
            (name, content, now, content, now),
        )
        self._conn.commit()

    def get_procedural_memory(self, name: Optional[str] = None) -> List[sqlite3.Row]:
        """Get procedural memory entries. If name is given, return just that one."""
        if name:
            return list(
                self._conn.execute("SELECT * FROM procedural_memory WHERE name = ?", (name,)).fetchall()
            )
        return list(
            self._conn.execute("SELECT * FROM procedural_memory ORDER BY updated_at DESC").fetchall()
        )


def _cosine_similarity(a: List[float], b: List[float]) -> float:
    if not a or not b:
        return 0.0
    n = min(len(a), len(b))
    a = a[:n]
    b = b[:n]
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)

