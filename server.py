"""
AgentBlack Vnext — FastAPI Web Server
Implements WebSockets for low-latency streaming of agent execution steps,
and REST APIs for calendar/reminders/profile operations.
"""

import os
import sys
import json
import asyncio
import logging
from logging.handlers import RotatingFileHandler
import threading
import psutil
from datetime import datetime, date
from pathlib import Path
from typing import Dict, Any, List, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import uvicorn

# Set up paths and logging
base_path = Path(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(str(base_path))

web_log_handler = RotatingFileHandler(
    "agent_black_web.log",
    maxBytes=5 * 1024 * 1024,
    backupCount=3,
    encoding="utf-8",
)
web_log_handler.setFormatter(logging.Formatter(
    "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
))
console_handler = logging.StreamHandler(sys.stdout)
console_handler.setFormatter(logging.Formatter("%(message)s"))

# Base root configuration
logging.basicConfig(
    level=logging.INFO,
    handlers=[web_log_handler, console_handler]
)

# Explicitly configure our project loggers to bypass Uvicorn logger overrides
for logger_name in ("agent_black_web", "agent_black"):
    lgr = logging.getLogger(logger_name)
    lgr.setLevel(logging.INFO)
    lgr.propagate = False
    # Avoid adding handlers repeatedly if reloaded
    if not lgr.handlers:
        lgr.addHandler(web_log_handler)
        lgr.addHandler(console_handler)

logger = logging.getLogger("agent_black_web")


from runtime.orchestrator import Orchestrator
from managers.system_notifier import SystemNotifier
from config import DEFAULT_CONFIG

# Global variables
app = FastAPI(title="AgentBlack Web Control Center")
main_loop: Optional[asyncio.AbstractEventLoop] = None
orch: Optional[Orchestrator] = None
system_notifier: Optional[SystemNotifier] = None
active_threads: Dict[str, threading.Thread] = {}
thread_lock = threading.Lock()

# Add CORS middleware to support local frontend development server
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── WebSocket Connection Manager ───────────────────────────────────────────

class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
        logger.info(f"WebSocket client connected. Total connections: {len(self.active_connections)}")

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
            logger.info(f"WebSocket client disconnected. Total connections: {len(self.active_connections)}")

    async def broadcast(self, message: Dict[str, Any]):
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception as e:
                # Silently handle disconnected/stale sockets
                pass

manager = ConnectionManager()

# ─── Pydantic Request Models ────────────────────────────────────────────────

class SessionGoal(BaseModel):
    goal: str

class ScratchpadUpdate(BaseModel):
    content: str

class CalendarEventRequest(BaseModel):
    title: str
    category: str
    importance: str
    start_year: int
    start_month: int
    start_day: int
    start_hour: int = 0
    start_minute: int = 0
    end_year: Optional[int] = None
    end_month: Optional[int] = None
    end_day: Optional[int] = None
    end_hour: Optional[int] = None
    end_minute: Optional[int] = None
    is_all_day: bool = False
    location: str = ""
    description: str = ""
    people: List[str] = []
    recurrence_rule: Optional[Dict[str, Any]] = None

class ReminderRequest(BaseModel):
    year: int
    month: int
    day: int
    hour: int
    minute: int
    second: int = 0
    text: str

class RescheduleRequest(BaseModel):
    start_year: int
    start_month: int
    start_day: int
    start_hour: int
    start_minute: int

class MemoryRequest(BaseModel):
    content: str
    memory_type: str = "semantic"
    session_id: Optional[str] = None

# ─── Agent Execution Background Thread ──────────────────────────────────────

def run_agent_loop(session_id: str):
    """Executes the orchestrator loop for a session in a separate thread."""
    global main_loop, orch
    
    def on_event(event_type: str, payload: Dict[str, Any]):
        if event_type == "llm_request_started":
            logger.info(
                "  [Brain]   > Calling %s (attempt %s, timeout %ss)",
                payload.get("model", "unknown"),
                payload.get("attempt", "?"),
                payload.get("timeout_seconds", "?"),
            )
        elif event_type == "llm_request_error":
            logger.error("  [API Error] > %s", payload.get("exact_error", payload.get("api_message", "Unknown API error")))
            logger.error(
                "                model=%s status=%s elapsed=%ss retry=%s",
                payload.get("model", "unknown"),
                payload.get("status_code") or "unknown",
                payload.get("elapsed_seconds", "?"),
                payload.get("will_retry", False),
            )
        elif event_type == "llm_deadline_retry":
            logger.warning(
                "  [Retry]   > Provider timeout; retrying %s/%s",
                payload.get("attempt", "?"),
                payload.get("max_attempts", "?"),
            )
        elif event_type == "llm_model_failover":
            logger.warning(
                "  [Failover] > %s -> %s (%s)",
                payload.get("from_model", "unknown"),
                payload.get("to_model", "unknown"),
                payload.get("reason", "provider failure"),
            )
        elif event_type == "thought":
            text = str(payload.get("text", "")).strip()
            is_final = False
            if text.startswith("{") and "assistant_response" in text:
                try:
                    data = json.loads(text)
                    text = data.get("assistant_response", "")
                    if data.get("done", False):
                        is_final = True
                except:
                    pass
            if text and not is_final:
                logger.info("  [Thought] > %s", text)
        elif event_type == "tool_call":
            tool_name = payload.get("name")
            if tool_name == "run_terminal_command":
                cmd = payload.get("args", {}).get("command", "")
                logger.info("  [Command] > %s", cmd)
            else:
                logger.info("  [Action]  > Calling %s...", tool_name)
        elif event_type == "tool_result":
            tool_name = payload.get("name")
            if tool_name == "run_terminal_command":
                raw = payload.get("raw", {})
                is_error = False
                if isinstance(raw, dict):
                    err_msg = raw.get("error")
                    code = raw.get("code")
                    if err_msg or (code is not None and code != 0):
                        is_error = True
                if is_error:
                    outstr = str(raw).strip()
                    logger.error("  ┌── Terminal Error ───────────────────")
                    for line in outstr.split("\n"):
                        logger.error("  │ %s", line)
                    logger.error("  └──────────────────────────────────────")
            else:
                logger.info("  [Result]  > %s finished", tool_name)
        if main_loop and main_loop.is_running():
            asyncio.run_coroutine_threadsafe(
                manager.broadcast({
                    "type": "agent_event",
                    "session_id": session_id,
                    "event_type": event_type,
                    "payload": payload
                }),
                main_loop
            )

    try:
        if main_loop and main_loop.is_running():
            asyncio.run_coroutine_threadsafe(
                manager.broadcast({
                    "type": "status_change",
                    "session_id": session_id,
                    "status": "running"
                }),
                main_loop
            )
        
        # Run orchestrator
        res = orch.run(session_id=session_id, on_event=on_event)
        
        # Send outcome
        if main_loop and main_loop.is_running():
            status = res.get("status") if isinstance(res, dict) else None
            if status == "needs_approval":
                asyncio.run_coroutine_threadsafe(
                    manager.broadcast({
                        "type": "approval_required",
                        "session_id": session_id,
                        "task_id": res.get("task_id"),
                        "approval_id": res.get("approval_id"),
                        "status": "awaiting_approval"
                    }),
                    main_loop
                )
            elif status == "completed":
                asyncio.run_coroutine_threadsafe(
                    manager.broadcast({
                        "type": "agent_completed",
                        "session_id": session_id,
                        "result": res,
                        "inline_cards": res.get("inline_cards", {}) if isinstance(res, dict) else {},
                        "status": "completed"
                    }),
                    main_loop
                )
            elif status == "stopped":
                reason = res.get("reason", "")
                if "cancelled" in reason:
                    asyncio.run_coroutine_threadsafe(
                        manager.broadcast({
                            "type": "session_cancelled",
                            "session_id": session_id,
                            "status": "cancelled"
                        }),
                        main_loop
                    )
                elif "paused" in reason:
                    asyncio.run_coroutine_threadsafe(
                        manager.broadcast({
                            "type": "status_change",
                            "session_id": session_id,
                            "status": "paused"
                        }),
                        main_loop
                    )
                else:
                    asyncio.run_coroutine_threadsafe(
                        manager.broadcast({
                            "type": "agent_error",
                            "session_id": session_id,
                            "error": f"Supervisor stopped execution: {reason}",
                            "status": "error"
                        }),
                        main_loop
                    )
            else:
                asyncio.run_coroutine_threadsafe(
                    manager.broadcast({
                        "type": "status_change",
                        "session_id": session_id,
                        "status": status or "idle"
                    }),
                    main_loop
                )
    except Exception as e:
        logger.error(f"Error in background execution thread: {e}", exc_info=True)
        api_error = getattr(e, "agentblack_api_error", None) or {
            "provider": "Unknown",
            "model": getattr(getattr(orch, "llm", None), "_model_name", "unknown"),
            "attempt": None,
            "elapsed_seconds": None,
            "exception_type": f"{e.__class__.__module__}.{e.__class__.__name__}",
            "status_code": None,
            "api_message": str(e),
            "exact_error": f"{e.__class__.__module__}.{e.__class__.__name__}: {e}",
        }
        api_error = {**api_error, "will_retry": False}
        try:
            now = __import__("time").time()
            orch.store._conn.execute(
                "UPDATE tasks SET status = 'failed', updated_at = ? "
                "WHERE session_id = ? AND status = 'in_progress'",
                (now, session_id),
            )
            orch.store._conn.commit()
            orch.store.set_session_status(session_id, "error")
            is_deadline = "deadline exceeded" in str(e).lower() or "504" in str(e).lower()
            orch.store.add_event(
                session_id=session_id,
                type="execution_error",
                payload={
                    "code": "provider_timeout" if is_deadline else "execution_error",
                    "message": api_error["exact_error"],
                    "details": api_error,
                    "retryable": is_deadline,
                },
            )
        except Exception:
            logger.exception("Failed to persist execution failure for session %s", session_id)
        if main_loop and main_loop.is_running():
            is_deadline = "deadline exceeded" in str(e).lower() or "504" in str(e).lower()
            asyncio.run_coroutine_threadsafe(
                manager.broadcast({
                    "type": "agent_error",
                    "session_id": session_id,
                    "error": api_error["exact_error"],
                    "details": api_error,
                    "summary": "Google Gemini request timed out" if is_deadline else "Agent execution failed",
                    "error_code": "provider_timeout" if is_deadline else "execution_error",
                    "retryable": is_deadline,
                    "status": "error"
                }),
                main_loop
            )
    finally:
        with thread_lock:
            active_threads.pop(session_id, None)
        # A prompt can arrive while the provider call is still blocking. Once
        # this worker releases, immediately pick up any durable queued work.
        try:
            pending = orch.store._conn.execute(
                "SELECT 1 FROM tasks WHERE session_id = ? AND status = 'pending' LIMIT 1",
                (session_id,),
            ).fetchone()
            if pending:
                orch.store.set_session_status(session_id, "active")
                start_session_execution(session_id)
        except Exception:
            logger.exception("Failed to restart queued work for session %s", session_id)

def start_session_execution(session_id: str):
    """Spawns execution thread for a session if not already running."""
    with thread_lock:
        if session_id in active_threads and active_threads[session_id].is_alive():
            logger.info(f"Session {session_id} is already executing.")
            return False
        
        thread = threading.Thread(
            target=run_agent_loop,
            args=(session_id,),
            daemon=True,
            name=f"Agent-{session_id[:8]}"
        )
        active_threads[session_id] = thread
        thread.start()
        logger.info(f"Started execution thread for session: {session_id}")
        return True

# ─── REST Endpoint handlers ──────────────────────────────────────────────────

@app.get("/api/sys-info")
def get_sys_info():
    """Returns real-time server health and system specs."""
    try:
        cpu_usage = psutil.cpu_percent(interval=None)
        memory = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        
        # Read key quota indicator (approximate)
        keys_loaded = len(DEFAULT_CONFIG.get("google_api_keys", [])) + (1 if DEFAULT_CONFIG.get("api_key") else 0)
        
        return {
            "cpu": cpu_usage,
            "ram": memory.percent,
            "disk": disk.percent,
            "keys_loaded": keys_loaded,
            "os": sys.platform,
            "status": "online"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/sessions")
def list_sessions():
    """Lists past and active agent sessions."""
    try:
        rows = orch.store._conn.execute(
            "SELECT session_id, goal, status, created_at, updated_at FROM sessions ORDER BY created_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/sessions")
def create_session(goal_request: SessionGoal):
    """Creates a new autonomous execution session."""
    try:
        session_id = orch.create_session(goal_request.goal)
        start_session_execution(session_id)
        return {"session_id": session_id, "status": "active"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/sessions/{session_id}")
def get_session_status(session_id: str):
    """Returns detailed status and task list for a session."""
    try:
        status_data = orch.status(session_id)
        # Check if currently active in thread pool
        with thread_lock:
            is_active = session_id in active_threads
        status_data["session"]["is_active"] = is_active
        return status_data
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found.")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/scratchpad")
def get_scratchpad():
    """Retrieves current scratchpad markdown contents."""
    try:
        content = orch._scratchpad.read()
        return {"content": content}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/scratchpad")
def update_scratchpad(update: ScratchpadUpdate):
    """Updates the scratchpad.md file and synchronizes agent memory."""
    try:
        orch._scratchpad.write(update.content)
        return {"success": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/calendar")
def list_calendar_events(
    start: Optional[str] = None,
    end: Optional[str] = None,
    category: Optional[str] = None,
    limit: int = 50
):
    """Lists calendar events from SQLite."""
    try:
        start_date = date.fromisoformat(start) if start else None
        end_date = date.fromisoformat(end) if end else None
        events = orch.calendar_manager.list_events(
            start_date=start_date,
            end_date=end_date,
            category=category,
            limit=limit
        )
        return events
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/calendar")
def add_calendar_event(event: CalendarEventRequest):
    """Creates a new calendar event with AIE alert structures."""
    try:
        start_dt = datetime(event.start_year, event.start_month, event.start_day, event.start_hour, event.start_minute)
        end_dt = None
        if all(v is not None for v in [event.end_year, event.end_month, event.end_day]):
            end_dt = datetime(event.end_year, event.end_month, event.end_day, event.end_hour or event.start_hour, event.end_minute or event.start_minute)
            
        res = orch.calendar_manager.add_event(
            title=event.title,
            category=event.category,
            importance=event.importance,
            start_datetime=start_dt,
            end_datetime=end_dt,
            is_all_day=event.is_all_day,
            location=event.location,
            description=event.description,
            people=event.people,
            recurrence_rule=event.recurrence_rule
        )
        return res
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/calendar/{event_id}")
def delete_calendar_event(event_id: str):
    """Soft-deletes a calendar event and cancels its alert chain."""
    try:
        parent_id = event_id.split("_")[0] if "_" in event_id else event_id
        res = orch.calendar_manager.delete_event(parent_id)
        return res
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/calendar/{event_id}")
def reschedule_calendar_event(event_id: str, req: RescheduleRequest):
    """Updates the start and end datetime of a calendar event (reschedule)."""
    try:
        parent_id = event_id.split("_")[0] if "_" in event_id else event_id
        event = orch.calendar_manager.get_event(parent_id)
        if not event:
            raise HTTPException(status_code=404, detail=f"Event {parent_id} not found.")
        
        orig_start = datetime.fromisoformat(event["start"])
        orig_end = datetime.fromisoformat(event["end"])
        duration = orig_end - orig_start
        
        new_start = datetime(
            req.start_year,
            req.start_month,
            req.start_day,
            req.start_hour,
            req.start_minute
        )
        new_end = new_start + duration
        
        res = orch.calendar_manager.update_event(
            parent_id,
            start_datetime=new_start.isoformat(),
            end_datetime=new_end.isoformat()
        )
        return res
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/calendar/{event_id}/edit")
def edit_calendar_event(event_id: str, event: CalendarEventRequest):
    """Updates all fields of an existing calendar event and regenerates alert chains."""
    try:
        parent_id = event_id.split("_")[0] if "_" in event_id else event_id
        start_dt = datetime(event.start_year, event.start_month, event.start_day, event.start_hour, event.start_minute)
        end_dt = None
        if all(v is not None for v in [event.end_year, event.end_month, event.end_day]):
            end_dt = datetime(event.end_year, event.end_month, event.end_day, event.end_hour or event.start_hour, event.end_minute or event.start_minute)
        
        updates = {
            "title": event.title,
            "category": event.category,
            "importance": event.importance,
            "start_datetime": start_dt.isoformat(),
            "end_datetime": end_dt.isoformat() if end_dt else start_dt.isoformat(),
            "is_all_day": event.is_all_day,
            "location": event.location,
            "description": event.description,
            "people": event.people,
            "recurrence_rule": event.recurrence_rule
        }
        
        res = orch.calendar_manager.update_event(parent_id, **updates)
        return res
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/reminders")
def list_reminders(status: str = "pending"):
    """Lists reminders filtered by status."""
    try:
        reminders = orch.reminder_manager.get_reminders_by_status(status)
        formatted = []
        for r in reminders:
            utc_dt = r.target_datetime_utc
            if isinstance(utc_dt, str):
                utc_dt = datetime.fromisoformat(utc_dt.replace('Z', '+00:00'))
            
            # Convert to local timezone
            local_dt = utc_dt.astimezone(datetime.now().astimezone().tzinfo)
            formatted.append({
                "id": r.id,
                "text": r.reminder_text,
                "target_time": local_dt.isoformat(),
                "status": r.status,
                "is_recurring": getattr(r, 'is_recurring', False)
            })
        return formatted
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/reminders")
def add_reminder(rem: ReminderRequest):
    """Creates a basic reminder."""
    try:
        target_local_datetime = datetime(rem.year, rem.month, rem.day, rem.hour, rem.minute, rem.second)
        reminder = orch.reminder_manager.add_reminder(
            target_local_datetime=target_local_datetime,
            reminder_text=rem.text
        )
        return {"status": "success", "id": reminder.id if reminder else None}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/reminders/{reminder_id}")
def cancel_reminder(reminder_id: str):
    """Cancels a pending reminder."""
    try:
        success, message = orch.reminder_manager.update_reminder_status(reminder_id, "cancelled")
        return {"success": success, "message": message}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/memories")
def list_memories(session_id: Optional[str] = None):
    """Retrieves semantic memory facts and user profile key-values."""
    try:
        # User profile
        profile = orch.ucm.get_user_profile()
        
        # Fetch semantic facts from DB
        facts = []
        if session_id:
            rows = orch.store._conn.execute(
                "SELECT memory_id AS id, content, created_at FROM memories WHERE memory_type = 'semantic' AND session_id = ?",
                (session_id,)
            ).fetchall()
            facts = [dict(r) for r in rows]
        else:
            rows = orch.store._conn.execute(
                "SELECT memory_id AS id, content, created_at, session_id FROM memories WHERE memory_type = 'semantic' ORDER BY created_at DESC LIMIT 100"
            ).fetchall()
            facts = [dict(r) for r in rows]
            
        return {
            "profile": profile,
            "facts": facts
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/memories/{fact_id}")
def delete_memory(fact_id: str):
    """Removes a fact from long-term memory."""
    try:
        orch.store.delete_memory(fact_id)
        return {"success": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/memories")
def add_memory(req: MemoryRequest):
    """Adds a semantic fact or todo item to memory."""
    try:
        session_id = req.session_id
        if not session_id and orch:
            session_id = orch._current_session_id
        if not session_id:
            # Fallback to most recent session
            rows = orch.store._conn.execute(
                "SELECT session_id FROM sessions ORDER BY created_at DESC LIMIT 1"
            ).fetchone()
            if rows:
                session_id = rows["session_id"]
        
        if not session_id:
            raise HTTPException(status_code=400, detail="No active session found to associate memory.")
            
        mid = orch.store.add_memory(
            session_id=session_id,
            memory_type=req.memory_type,
            content=req.content
        )
        return {"success": True, "memory_id": mid}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/files")
def read_workspace_file(path: str):
    """Reads a file from the workspace."""
    try:
        proj_dir = Path(os.getcwd()).resolve()
        # Clean/resolve path
        cleaned_path = path.strip().replace('\\', '/')
        if cleaned_path.startswith('./'):
            cleaned_path = cleaned_path[2:]
        file_path = (proj_dir / cleaned_path).resolve()
        
        # Security sandbox check
        if not str(file_path).lower().startswith(str(proj_dir).lower()):
            raise HTTPException(status_code=403, detail="Access denied: path is outside the project directory.")
        if not file_path.exists():
            raise HTTPException(status_code=404, detail=f"File {path} not found.")
        if file_path.is_dir():
            raise HTTPException(status_code=400, detail=f"Path {path} is a directory, not a file.")
            
        content = file_path.read_text(encoding="utf-8", errors="replace")
        return {"content": content}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/files")
def write_workspace_file(path: str, body: ScratchpadUpdate):
    """Writes/edits a file in the workspace."""
    try:
        proj_dir = Path(os.getcwd()).resolve()
        cleaned_path = path.strip().replace('\\', '/')
        if cleaned_path.startswith('./'):
            cleaned_path = cleaned_path[2:]
        file_path = (proj_dir / cleaned_path).resolve()
        
        # Security sandbox check
        if not str(file_path).lower().startswith(str(proj_dir).lower()):
            raise HTTPException(status_code=403, detail="Access denied: path is outside the project directory.")
        
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(body.content, encoding="utf-8")
        return {"success": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ─── Vault REST Endpoints ───────────────────────────────────────────────────

@app.get("/api/vault/status")
def get_vault_status():
    """Returns lock status and setup metadata of the vault."""
    try:
        return orch.vault_manager.status()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/vault/unlock")
def unlock_vault(body: Dict[str, str]):
    """Unlocks the vault with the PIN in memory."""
    try:
        pin = body.get("pin", "")
        res = orch.vault_manager.unlock(pin)
        return res
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/vault/lock")
def lock_vault():
    """Locks the vault, clearing the PIN key from memory."""
    try:
        res = orch.vault_manager.lock()
        return res
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/vault/entries")
def list_vault_entries(category: Optional[str] = None):
    """Lists vault credential entries. Passwords remain masked if locked."""
    try:
        res = orch.vault_manager.list_entries(category)
        return res
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/vault/entries/{entry_id}")
def get_vault_entry(entry_id: str):
    """Retrieves detailed credentials for an entry."""
    try:
        res = orch.vault_manager.get_entry(entry_id)
        return res
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/vault/entries")
def add_vault_entry(body: Dict[str, Any]):
    """Creates a new vault entry."""
    try:
        res = orch.vault_manager.add_entry(
            name=body.get("name", ""),
            category=body.get("category", ""),
            platform=body.get("platform", ""),
            email=body.get("email", ""),
            username=body.get("username", ""),
            password=body.get("password", ""),
            recovery_email=body.get("recovery_email", ""),
            phone_number=body.get("phone_number", ""),
            has_2fa=body.get("has_2fa", False),
            notes=body.get("notes", "")
        )
        return res
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/vault/entries/{entry_id}")
def delete_vault_entry(entry_id: str):
    """Deletes an entry from the vault."""
    try:
        res = orch.vault_manager.delete_entry(entry_id)
        return res
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ─── WebSocket Endpoint ─────────────────────────────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            # Wait for message from client
            data = await websocket.receive_text()
            try:
                msg = json.loads(data)
                action = msg.get("action")
                
                if action == "chat":
                    session_id = msg.get("session_id")
                    text = msg.get("text")
                    if not session_id or not text:
                        continue
                    
                    # Add prompt
                    task_id = orch.add_user_prompt(session_id, text)
                    # Run background loop
                    started = start_session_execution(session_id)
                    logger.info(
                        "Chat accepted session=%s task=%s state=%s",
                        session_id,
                        task_id,
                        "started" if started else "queued",
                    )
                    await websocket.send_json({
                        "type": "chat_accepted",
                        "session_id": session_id,
                        "task_id": task_id,
                        "state": "started" if started else "queued",
                    })
                    
                elif action == "notification_response":
                    notif_id = msg.get("notification_id")
                    response = msg.get("response")
                    snooze_mins = msg.get("snooze_minutes")
                    
                    if notif_id and response:
                        handled = system_notifier.handle_user_input_from_web(
                            notification_id=notif_id,
                            action=response,
                            snooze_minutes=snooze_mins
                        )
                        await websocket.send_json({
                            "type": "notification_handled",
                            "notification_id": notif_id,
                            "success": handled
                        })
                        
                elif action == "approve":
                    approval_id = msg.get("approval_id")
                    allow = msg.get("allow", False)
                    session_id = msg.get("session_id")
                    
                    if approval_id and session_id:
                        orch.approve(approval_id=approval_id, allow=allow)
                        await websocket.send_json({
                            "type": "approval_processed",
                            "approval_id": approval_id,
                            "allow": allow
                        })
                        # Resume thread
                        start_session_execution(session_id)
                        
                elif action == "cancel":
                    session_id = msg.get("session_id")
                    if session_id:
                        orch.cancel(session_id)
                        logger.info("Cancellation requested for session=%s", session_id)
                        await websocket.send_json({
                            "type": "session_cancel_requested",
                            "session_id": session_id,
                            "message": "Cancellation requested. The current provider call may take up to the request timeout to release."
                        })
                        
                elif action == "ping":
                    await websocket.send_json({"type": "pong"})
                    
            except json.JSONDecodeError:
                logger.warning("WebSocket received invalid JSON string.")
            except Exception as e:
                logger.error(f"Error handling WebSocket message: {e}", exc_info=True)
                await websocket.send_json({"type": "error", "message": str(e)})
                
    except WebSocketDisconnect:
        manager.disconnect(websocket)

# ─── Lifespan and Server Startup ───────────────────────────────────────────

@app.on_event("startup")
async def startup_event():
    global main_loop, orch, system_notifier
    main_loop = asyncio.get_running_loop()
    
    # Initialize Core modules
    config = DEFAULT_CONFIG.copy()
    google_key = os.environ.get("GOOGLE_API_KEY")
    if not google_key:
        for i in range(1, 11):
            if os.environ.get(f"GOOGLE_API_KEY_{i}"):
                google_key = os.environ.get(f"GOOGLE_API_KEY_{i}")
                break
    config["api_key"] = google_key
    
    # Notifier
    system_notifier = SystemNotifier(config)
    system_notifier.on_notification_hook = lambda notification: asyncio.run_coroutine_threadsafe(
        manager.broadcast({"type": "notification", "data": notification}),
        main_loop
    )
    
    # Orchestrator
    orch = Orchestrator(base_path=base_path, config=config, system_notifier=system_notifier)
    system_notifier.set_core_reference(orch)
    
    # Assign cross-references on Orchestrator
    # This matches the modified __init__ / _init_tools
    logger.info("FastAPI backend services initialized.")

@app.on_event("shutdown")
async def shutdown_event():
    global system_notifier, orch
    if system_notifier:
        system_notifier.stop_notification_thread()
    if orch:
        orch.close()
    logger.info("FastAPI web server shutdown.")

# Serve Static files from 'ui/dist' if built
ui_dist_path = base_path / "ui" / "dist"
if ui_dist_path.exists():
    app.mount("/", StaticFiles(directory=str(ui_dist_path), html=True), name="static")
else:
    @app.get("/")
    def index_fallback():
        return {
            "status": "online",
            "message": "FastAPI Web Server is running. Frontend UI dist folder ('ui/dist') not found yet. Run Vite build to generate client assets.",
            "api_docs": "/docs"
        }

if __name__ == "__main__":
    # Host server on all interfaces, port 8000
    reload_enabled = os.getenv("UVICORN_RELOAD", "false").lower() in ("1", "true", "yes")
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=reload_enabled)
