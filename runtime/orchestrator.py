"""
AgentBlack Vnext — Unified Orchestrator
Single-loop autonomous agent with UCM-backed context management.

Architecture:
    CLI → Orchestrator → UCM (Read) → LLM → Tool Bus → UCM (Write) → UCM (Manage)
"""

from __future__ import annotations

import json
import logging
import os
import platform
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional
from datetime import datetime

from agents.supervisor import SupervisorAgent
from config import DEFAULT_CONFIG
from llm.gemini_client import GeminiClient
from llm.prompts import VNEXT_CONTROLLER_SYSTEM
from runtime.context_manager import ContextController
from runtime.policy import RuntimePolicy, policy_from_config
from runtime.scratchpad import ScratchpadManager
from runtime.session_manager import SessionManager
from runtime.state_store import StateStore
from runtime.tool_bus import ToolBus, ToolMeta
from tools.file_tools import FileTools
from tools.memory_tools import MemoryTools
from tools.scratchpad_tools import ScratchpadTools
from tools.system_tools import SystemTools
from tools.web_tools import HybridWebTools
from tools.code_tools import CodeTools
from tools.todo_tools import TodoTools
from tools.time_tools import TimeTools
from tools.reminder_tool import ReminderTools
from managers.reminder_manager import ReminderManager
from tools.smart_notifications import SmartNotificationTools
from managers.calendar_manager import CalendarManager
from tools.calendar_tools import CalendarTools
from vault.vault_manager import VaultManager
from vault.vault_tools import VaultTools
from tools.card_tools import CardTools


logger = logging.getLogger("agent_black.runtime.orchestrator")


class Orchestrator:
    def __init__(
        self,
        *,
        base_path: Path,
        config: Optional[Dict[str, Any]] = None,
        policy: Optional[RuntimePolicy] = None,
        system_notifier: Optional[Any] = None,
    ) -> None:
        self.base_path = base_path
        self.config = DEFAULT_CONFIG.copy()
        if config:
            self.config.update(config)
        self.policy = policy or policy_from_config(self.config)
        self.system_notifier = system_notifier

        # --- State & Sessions ---
        self.sessions = SessionManager(base_path=self.base_path)
        self.store: StateStore = self.sessions.store

        # --- LLM ---
        self.llm = GeminiClient(
            api_key=self.config.get("api_key") or "",
            api_keys=self.config.get("google_api_keys") or [],
            model_name=self.config.get("model_name") or "models/gemini-3.5-flash",
            fallback_model_name=self.config.get("fallback_model_name") or "models/gemini-3-flash-preview",
            request_timeout_s=self.config.get("llm_request_timeout_s", 120),
            deadline_retries=self.config.get("llm_deadline_retries", 3),
            generation_config={
                "temperature": self.config.get("temperature", 0.4),
                "max_output_tokens": self.config.get("max_output_tokens", 4096),
                "top_p": self.config.get("top_p", 0.9),
            },
        )

        # --- UCM (Ultimate Context Manager) ---
        data_path = self.base_path / self.config.get("data_path", "data")
        data_path.mkdir(parents=True, exist_ok=True)

        self._scratchpad = ScratchpadManager(
            path=self.base_path / self.config.get("scratchpad_path", "data/scratchpad.md")
        )
        embed_fn = None
        if self.config.get("enable_vector_memory", True):
            emb_model = self.config.get("embedding_model", "models/text-embedding-004")
            embed_fn = lambda text: self.llm.embed_text(text, model=emb_model)

        self.ucm = ContextController(
            store=self.store,
            scratchpad=self._scratchpad,
            embed_fn=embed_fn,
            config=self.config,
        )

        # --- Supervisor ---
        self.supervisor = SupervisorAgent()

        # --- Tool Bus ---
        self.tool_bus = ToolBus(store=self.store, policy=self.policy)
        self._tool_declarations: List[Dict[str, Any]] = []
        self._current_session_id: Optional[str] = None  # Tracked for memory tools
        self._env_context = self._build_env_context()
        self._init_tools()

    def _build_env_context(self) -> str:
        """Resolve real OS, shell, and user folder paths (e.g. OneDrive Desktop)."""
        sys_name = platform.system()
        desktop_dir = str(Path.home() / "Desktop")
        documents_dir = str(Path.home() / "Documents")
        if sys_name == "Windows":
            try:
                import winreg
                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
                ) as key:
                    raw_desktop, _ = winreg.QueryValueEx(key, "Desktop")
                    desktop_dir = os.path.expandvars(raw_desktop)
                    try:
                        raw_docs, _ = winreg.QueryValueEx(key, "Personal")
                        documents_dir = os.path.expandvars(raw_docs)
                    except OSError:
                        pass
            except Exception:
                pass
            shell_hint = "Windows cmd.exe (do NOT use Linux flags like 'mkdir -p'; use 'mkdir \"path\"')"
        else:
            shell_hint = "POSIX shell"
        return (
            f"[SYSTEM ENVIRONMENT: OS={sys_name} {platform.release()}, Shell={shell_hint}, "
            f"WorkingDir={self.base_path}, Desktop={desktop_dir}, Documents={documents_dir}]"
        )

    def close(self) -> None:
        self.llm.clear_session("*")  # Clear all chat sessions
        self.sessions.close()

    def create_session(self, goal: str) -> str:
        handle = self.sessions.create(goal=goal, meta={"created_by": "cli"})
        return handle.session_id

    def add_user_prompt(self, session_id: str, user_input: str) -> str:
        """Injects a user message as a new task into a continuous session."""
        task_id = self.store.add_task(
            session_id=session_id,
            title="Interactive User Prompt",
            details=user_input,
            risk="low",
            parent_task_id=None
        )
        self.store.set_session_status(session_id, "active")
        return task_id

    def approve(self, *, approval_id: str, allow: bool) -> None:
        row = self.store._conn.execute(
            "SELECT * FROM approvals WHERE approval_id = ?",
            (approval_id,),
        ).fetchone()
        if not row:
            raise KeyError(f"Unknown approval_id: {approval_id}")
        self.store.decide_approval(
            approval_id=approval_id,
            status="approved" if allow else "rejected",
            decision={"allow": allow},
        )
        if allow:
            self.store.set_task_status(row["task_id"], "pending")
        else:
            self.store.set_task_status(row["task_id"], "failed")

    def cancel(self, session_id: str) -> None:
        import time
        self.sessions.cancel(session_id)
        # Cancel any active/pending tasks in the session to avoid queueing or out-of-order execution on reactivation
        self.store._conn.execute(
            "UPDATE tasks SET status = 'cancelled', updated_at = ? WHERE session_id = ? AND status IN ('pending', 'in_progress', 'needs_approval')",
            (time.time(), session_id)
        )
        self.store._conn.commit()

    def _reconstruct_task_result(self, task_id: str, result_json: Optional[str]) -> Optional[Dict[str, Any]]:
        if not result_json:
            return None
        try:
            result = json.loads(result_json)
        except Exception:
            return None
            
        if not isinstance(result, dict):
            return result

        # If inline_cards is missing or empty, try to recover from tool_calls
        if not result.get("inline_cards"):
            try:
                # Query tool calls for this task
                rows = self.store._conn.execute(
                    "SELECT output_json FROM tool_calls WHERE task_id = ? AND tool_name = 'render_card' AND status = 'succeeded'",
                    (task_id,),
                ).fetchall()
                recovered_cards = {}
                for r in rows:
                    if not r["output_json"]:
                        continue
                    try:
                        out = json.loads(r["output_json"])
                        card = out.get("result")
                        if isinstance(card, dict) and "group_id" in card:
                            gid = card.get("group_id") or "default"
                            if gid not in recovered_cards:
                                recovered_cards[gid] = []
                            recovered_cards[gid].append({
                                "title": card.get("title", ""),
                                "width": card.get("width", "md"),
                                "widget_code": card.get("widget_code", ""),
                                "new_row": bool(card.get("new_row", False)),
                                "row_total": int(card.get("row_total", 1)),
                                "group_id": gid
                            })
                    except Exception:
                        pass
                if recovered_cards:
                    result["inline_cards"] = recovered_cards
            except Exception as e:
                logger.error(f"Failed to recover inline cards: {e}")
                
        return result

    def status(self, session_id: str) -> Dict[str, Any]:
        s = self.store.get_session(session_id)
        tasks = self.store.list_tasks(session_id)
        open_task = self.store.get_next_ready_task(session_id)
        events = self.store.list_events(session_id, limit=20)
        
        # Fetch detailed history
        events_rows = self.store._conn.execute(
            "SELECT type, created_at, payload_json FROM events WHERE session_id = ? ORDER BY created_at ASC",
            (session_id,),
        ).fetchall()
        tool_calls_rows = self.store._conn.execute(
            "SELECT tool_call_id, task_id, tool_name, args_json, started_at, finished_at, status, output_json FROM tool_calls WHERE session_id = ? ORDER BY started_at ASC",
            (session_id,),
        ).fetchall()
        
        return {
            "session": {
                "session_id": s.session_id,
                "goal": s.goal,
                "status": s.status,
                "updated_at": s.updated_at,
                "last_heartbeat_at": s.last_heartbeat_at,
                "active_key": f"...{self.llm._current_configured_key[-4:]}" if self.llm._current_configured_key else ""
            },
            "tasks": [
                {
                    "task_id": t["task_id"],
                    "title": t["title"],
                    "details": t["details"],
                    "status": t["status"],
                    "risk": t["risk"],
                    "created_at": t["created_at"],
                    "updated_at": t["updated_at"],
                    "result": self._reconstruct_task_result(t["task_id"], t["result_json"])
                }
                for t in tasks
            ],
            "next_task": (
                {"task_id": open_task["task_id"], "title": open_task["title"], "status": open_task["status"]}
                if open_task
                else None
            ),
            "recent_events": [
                {"type": e["type"], "created_at": e["created_at"]} for e in events
            ],
            "memory_stats": self.ucm.get_stats(session_id=session_id),
            "history": {
                "events": [
                    {
                        "type": e["type"],
                        "created_at": e["created_at"],
                        "payload": json.loads(e["payload_json"]) if e["payload_json"] else {}
                    }
                    for e in events_rows
                ],
                "tool_calls": [
                    {
                        "tool_call_id": tc["tool_call_id"],
                        "task_id": tc["task_id"],
                        "tool_name": tc["tool_name"],
                        "args": json.loads(tc["args_json"]) if tc["args_json"] else {},
                        "started_at": tc["started_at"],
                        "finished_at": tc["finished_at"],
                        "status": tc["status"],
                        "output": json.loads(tc["output_json"]) if tc["output_json"] else None
                    }
                    for tc in tool_calls_rows
                ]
            }
        }

    # ── Main Run Loop ──────────────────────────────────────────────────
    def run(
        self, 
        *, 
        session_id: str, 
        max_steps: Optional[int] = None,
        on_event: Optional[callable] = None
    ) -> Dict[str, Any]:
        session = self.store.get_session(session_id)
        if session.status == "paused":
            return {"status": "paused"}
        if session.status in ("cancelled", "completed"):
            return {"status": session.status}

        # Create single task if none exist (Vnext: no planner)
        if not self.store.list_tasks(session_id):
            self._create_task(session_id=session_id, goal=session.goal)

        # Track current session for memory tools
        self._current_session_id = session_id

        steps = 0
        repeated_failures = 0

        # Define wrapped on_event to persist API key events to database
        def orch_on_event(event_type: str, payload: Dict[str, Any]):
            if event_type in (
                "api_key_changing",
                "api_key_changed",
                "rate_limit_retry",
                "llm_request_started",
                "llm_request_error",
                "llm_deadline_retry",
                "llm_model_failover",
            ):
                self.store.add_event(
                    session_id=session_id,
                    type=event_type,
                    payload=payload
                )
            if on_event:
                on_event(event_type, payload)

        while True:
            session = self.store.get_session(session_id)
            self.store.heartbeat(session_id)

            # Supervisor check
            decision = self.supervisor.decide(
                repeated_failures=repeated_failures,
                max_failures=self.policy.max_repeated_failures_per_task,
                session_status=session.status,
            )
            if not decision.continue_run:
                self.store.add_event(
                    session_id=session_id,
                    type="supervisor_stop",
                    payload={"reason": decision.reason, "require_human": decision.require_human},
                )
                return {"status": "stopped", "reason": decision.reason, "require_human": decision.require_human}

            task = self.store.get_next_ready_task(session_id)
            if not task:
                self.store.set_session_status(session_id, "completed")
                return {"status": "completed"}

            if task["status"] == "needs_approval":
                open_approval = self.store.get_open_approval_for_task(
                    session_id=session_id, task_id=task["task_id"]
                )
                return {
                    "status": "needs_approval",
                    "task_id": task["task_id"],
                    "approval_id": open_approval["approval_id"] if open_approval else None,
                }

            self.store.set_task_status(task["task_id"], "in_progress")
            self.store.add_event(
                session_id=session_id,
                type="task_started",
                payload={"task_id": task["task_id"], "title": task["title"]},
            )

            result = self._execute_task(session_id=session_id, task_id=task["task_id"], on_event=orch_on_event)

            # Cancellation is cooperative: a blocking provider request may
            # return after Stop was pressed. Never let that stale result
            # resurrect a cancelled session or task.
            current_session = self.store.get_session(session_id)
            current_task = self._get_task(task["task_id"])
            if current_session.status == "cancelled" or current_task["status"] == "cancelled":
                return {"status": "stopped", "reason": "cancelled by user"}

            if result.get("status") == "needs_approval":
                return result
            if result.get("status") == "failed":
                repeated_failures += 1
                self.store.set_task_status(task["task_id"], "failed")
            else:
                repeated_failures = 0
                self.store.set_task_status(task["task_id"], "completed")
                self.store.set_session_status(session_id, "completed")
                return {"status": "completed", "text": result.get("text", ""), "inline_cards": result.get("inline_cards")}

            self.store.add_checkpoint(session_id=session_id, state={"last_task_id": task["task_id"]})
            steps += 1
            if max_steps is not None and steps >= max_steps:
                return {"status": "running", "session_id": session_id, "steps": steps}

    # ── Task Execution with UCM Write-Manage-Read Loop ─────────────────
    def _execute_task(self, *, session_id: str, task_id: str, on_event: Optional[callable] = None) -> Dict[str, Any]:
        task = self._get_task(task_id)
        signature_counter: Counter[str] = Counter()
        max_turns = int(self.config.get("max_agent_turns", 40))
        stall_limit = int(self.config.get("max_stalled_turns", 6))
        stalled_turns = 0
        previous_tool_calls = len(self.store.list_tool_calls(session_id=session_id, task_id=task_id))
        last_text = ""
        tool_results_buffer = ""
        manage_interval = 10  # Run UCM manage every N turns
        inline_cards: dict = {}  # Cards rendered in the final turn, bundled with the response

        for turn_idx in range(max_turns):
            # ── UCM READ PHASE ──────────────────────────────────────
            goal = self.store.get_session(session_id).goal
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            user_message = (
                f"Overall goal:\n{goal}\n\n"
                f"Current task:\n- Title: {task['title']}\n- Details: {task['details']}\n\n"
                f"Turn: {turn_idx + 1}/{max_turns}\n"
                f"[SYSTEM TIMESTAMP: The exact current date and time is {now_str}. This timestamp is strictly injected by the system, not the user. You MUST be time-aware in all your reasoning, logic, and web searches based on this exact date.]\n"
                f"{self._env_context}\n"
                "Proceed according to the behavior contract."
            )

            ctx = self.ucm.build_context(
                session_id=session_id,
                user_message=user_message,
                system_prompt=VNEXT_CONTROLLER_SYSTEM,
                tool_results=tool_results_buffer or None,
            )

            # Assemble full prompt with all memory context
            augmented_prompt = ctx.render_augmented_prompt()

            # ── LLM CALL ────────────────────────────────────────────
            if on_event:
                on_event("turn_start", {"turn": turn_idx + 1})

            turn = self.llm.generate_with_history(
                session_id=session_id,
                system_prompt=VNEXT_CONTROLLER_SYSTEM,
                user_prompt=augmented_prompt,
                tools=self._tool_declarations or None,
                on_event=on_event,
            )

            turn_calls = turn.function_calls or []
            if turn.text:
                last_text = turn.text

            # Reset tool results buffer for next turn
            tool_results_buffer = ""

            if turn.text:
                self.store.add_event(
                    session_id=session_id,
                    type="thought",
                    payload={"task_id": task_id, "text": turn.text}
                )
                if on_event:
                    on_event("thought", {"text": turn.text})

            # ── HANDLE: No tool calls (text/JSON response) ──────────
            if not turn_calls:
                control = self._parse_controller_response(turn.text)
                if control:
                    # UCM WRITE: capture memory updates
                    self._apply_memory_updates(
                        session_id=session_id,
                        task_id=task_id,
                        memory_updates=control.get("memory_updates") or [],
                    )
                    if bool(control.get("done")):
                        final_text = str(control.get("assistant_response") or "Completed.")
                        self.store.set_task_result(task_id, {"text": final_text, "inline_cards": inline_cards, "done": True})
                        # UCM WRITE: record outcome
                        self.ucm.write_observation(
                            session_id=session_id,
                            task_id=task_id,
                            content=f"User requested: '{task['details']}' -> Agent completed: {final_text[:200]}",
                        )
                        # inline_cards captured from the previous tool turn (the final render_card turn)
                        # are returned so the server can bundle them into the agent_completed broadcast.
                        return {"status": "ok", "text": final_text, "inline_cards": inline_cards}
                    stalled_turns += 1
                    # UCM WRITE: record intermediate state
                    next_step = control.get("next_step", "")
                    if next_step:
                        self.ucm.write_observation(
                            session_id=session_id,
                            task_id=task_id,
                            content=f"Planning next: {next_step}",
                        )
                else:
                    stalled_turns += 1

                if stalled_turns >= stall_limit:
                    break
                continue

            # ── HANDLE: Tool calls ──────────────────────────────────
            tool_outputs: List[str] = []
            # Reset inline_cards each turn so only the final turn's cards are kept
            inline_cards = {}
            render_card_count = 0  # Guard: prevent runaway card generation per turn
            MAX_CARDS_PER_TURN = 12  # Safety ceiling — more than this is almost always a loop

            for fc in turn_calls:
                name = fc.get("name")
                args = fc.get("args") or {}
                if not name:
                    continue

                # Per-turn render_card guard: if the LLM is generating cards beyond the
                # reasonable ceiling in a single turn, skip extra calls silently.
                # This stops the birthday-card infinite loop without restricting intentional dashboards.
                if name == "render_card":
                    render_card_count += 1
                    if render_card_count > MAX_CARDS_PER_TURN:
                        logger.warning(
                            "[Card Guard] Skipping render_card #%d — exceeded per-turn limit of %d. "
                            "Possible card loop detected.",
                            render_card_count, MAX_CARDS_PER_TURN
                        )
                        if on_event:
                            on_event("tool_result", {"name": name, "output": "[skipped: card limit reached]", "raw": {}})
                        continue

                # Loop detection
                sig = f"{name}:{json.dumps(args, sort_keys=True, default=str)}"
                signature_counter[sig] += 1
                if signature_counter[sig] > self.policy.max_repeated_tool_signature:
                    self.store.set_task_result(task_id, {"error": "tool_loop_detected", "signature": sig})
                    return {"status": "failed", "reason": "tool_loop_detected", "signature": sig}

                if on_event:
                    on_event("tool_call", {"name": name, "args": args})

                # Execute tool
                out = self.tool_bus.execute(
                    session_id=session_id, task_id=task_id, tool_name=name, args=args,
                )

                if on_event:
                    on_event("tool_result", {"name": name, "output": str(out)[:500], "raw": out})

                self.store.add_event(
                    session_id=session_id,
                    type="tool_called",
                    payload={"task_id": task_id, "tool": name},
                )
                self._capture_artifacts(
                    session_id=session_id, task_id=task_id,
                    tool_name=name, args=args, output=out,
                )

                if isinstance(out, dict) and out.get("error") == "approval_required":
                    return {"status": "needs_approval", "approval_id": out.get("approval_id"), "task_id": task_id}

                # Collect render_card outputs — these will be bundled with the final response
                # so the frontend can display them inside the chat bubble, not as standalone items.
                if name == "render_card" and isinstance(out, dict) and out.get("status") == "success":
                    gid = args.get("group_id", out.get("group_id", "default")) or "default"
                    if gid not in inline_cards:
                        inline_cards[gid] = []
                    inline_cards[gid].append({
                        "title": args.get("title", out.get("title", "")),
                        "widget_code": args.get("widget_code", ""),
                        "width": args.get("width", "md"),
                        "row_total": args.get("row_total", 1),
                        "new_row": args.get("new_row", False),
                        "group_id": gid,
                    })

                # Buffer tool output for next turn's context.
                # Web search results can be large and dense — give them the most room.
                # Other tools get a generous 16K which covers all realistic outputs.
                if name == "web_search":
                    out_str = str(out)[:65536]   # 64K for search results
                else:
                    out_str = str(out)[:16384]   # 16K for all other tools
                tool_outputs.append(f"Tool {name}: {out_str}")

                # UCM WRITE: record tool execution.
                # Keep the full 32K for web_search so episodic memory stores real data.
                ucm_content_limit = 32768 if name == "web_search" else 8192
                self.ucm.write_observation(
                    session_id=session_id,
                    task_id=task_id,
                    content=f"Executed {name}({json.dumps(args, default=str)[:200]}) → {out_str[:ucm_content_limit]}",
                )

            tool_results_buffer = "\n".join(tool_outputs)

            # Stall check
            current_tool_calls = len(self.store.list_tool_calls(session_id=session_id, task_id=task_id))
            if current_tool_calls > previous_tool_calls:
                stalled_turns = 0
                previous_tool_calls = current_tool_calls
            else:
                stalled_turns += 1

            # ── UCM MANAGE PHASE (periodic) ─────────────────────────
            if (turn_idx + 1) % manage_interval == 0:
                stats = self.ucm.manage(session_id=session_id)
                logger.debug("UCM manage at turn %d: %s", turn_idx + 1, stats)

            if stalled_turns >= stall_limit:
                break

        # ── Loop exhausted ──────────────────────────────────────────
        if last_text:
            self.store.set_task_result(task_id, {"text": last_text, "done": False, "partial": True})
            self.ucm.write_observation(
                session_id=session_id,
                task_id=task_id,
                content=f"User requested: '{task['details']}' -> Agent partially completed: {last_text[:200]}",
            )
            return {"status": "ok", "text": last_text}

        self.store.set_task_result(task_id, {"error": "autonomous_loop_stalled"})
        return {"status": "failed", "reason": "autonomous_loop_stalled"}

    # ── Tool Setup ─────────────────────────────────────────────────────
    def _init_tools(self) -> None:
        data_path = self.base_path / self.config.get("data_path", "data")
        data_path.mkdir(parents=True, exist_ok=True)

        system_tools = SystemTools(self.config)
        file_tools = FileTools(self.config, data_path)
        web_tools = HybridWebTools(self.config, llm=self.llm)

        decls: List[Dict[str, Any]] = []
        for t in (system_tools, file_tools, web_tools):
            if hasattr(t, "get_function_declarations"):
                decls.extend(t.get_function_declarations())

        # Register system tools
        self.tool_bus.register_tool_instance(
            tool_instance=system_tools,
            tool_meta={
                "run_terminal_command": ToolMeta(
                    name="run_terminal_command",
                    side_effects="danger",
                    timeout_s=self.config.get("default_tool_timeout_s", 60),
                    max_retries=self.config.get("default_tool_retries", 2),
                    retry_backoff_s=self.config.get("default_tool_retry_backoff_s", 1.5),
                ),
                "get_sys_info": ToolMeta(name="get_sys_info", side_effects="read", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            },
        )

        # Register file tools
        self.tool_bus.register_tool_instance(
            tool_instance=file_tools,
            tool_meta={
                "read_file": ToolMeta(name="read_file", side_effects="read", timeout_s=20, max_retries=1, retry_backoff_s=1.0),
                "list_files": ToolMeta(name="list_files", side_effects="read", timeout_s=20, max_retries=1, retry_backoff_s=1.0),
                "write_file": ToolMeta(
                    name="write_file",
                    side_effects="write",
                    timeout_s=30,
                    max_retries=self.config.get("default_tool_retries", 2),
                    retry_backoff_s=self.config.get("default_tool_retry_backoff_s", 1.5),
                    verifier=self._verify_write_file,
                ),
                "copy_file": ToolMeta(
                    name="copy_file",
                    side_effects="write",
                    timeout_s=30,
                    max_retries=self.config.get("default_tool_retries", 2),
                    retry_backoff_s=self.config.get("default_tool_retry_backoff_s", 1.5),
                ),
                "delete_file": ToolMeta(
                    name="delete_file",
                    side_effects="danger",
                    timeout_s=30,
                    max_retries=1,
                    retry_backoff_s=1.0,
                ),
            },
        )

        # Register web tools (routes to proprietary fast_search / research_agent)
        self.tool_bus.register_tool_instance(
            tool_instance=web_tools,
            tool_meta={
                "web_search": ToolMeta(
                    name="web_search",
                    side_effects="read",
                    timeout_s=max(60, int(self.config.get("default_tool_timeout_s", 60))),
                    max_retries=self.config.get("default_tool_retries", 2),
                    retry_backoff_s=self.config.get("default_tool_retry_backoff_s", 1.5),
                )
            },
        )

        # Register code tools
        code_tools = CodeTools(self.config, data_path)
        if hasattr(code_tools, "get_function_declarations"):
            decls.extend(code_tools.get_function_declarations())
        self.tool_bus.register_tool_instance(
            tool_instance=code_tools,
            tool_meta={
                "python": ToolMeta(name="python", side_effects="write", timeout_s=35, max_retries=1, retry_backoff_s=1.0),
                "analyze": ToolMeta(name="analyze", side_effects="read", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            },
        )

        # Register scratchpad tools
        scratchpad_tools = ScratchpadTools(self._scratchpad)
        if hasattr(scratchpad_tools, "get_function_declarations"):
            decls.extend(scratchpad_tools.get_function_declarations())
        self.tool_bus.register_tool_instance(
            tool_instance=scratchpad_tools,
            tool_meta={
                "write_scratchpad": ToolMeta(name="write_scratchpad", side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "read_scratchpad": ToolMeta(name="read_scratchpad", side_effects="read", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "clear_scratchpad": ToolMeta(name="clear_scratchpad", side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "list_scratchpad": ToolMeta(name="list_scratchpad", side_effects="read", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            },
        )

        # Register memory tools
        memory_tools = MemoryTools(self.ucm, session_id_fn=lambda: self._current_session_id)
        if hasattr(memory_tools, "get_function_declarations"):
            decls.extend(memory_tools.get_function_declarations())
        self.tool_bus.register_tool_instance(
            tool_instance=memory_tools,
            tool_meta={
                "remember_fact": ToolMeta(name="remember_fact", side_effects="write", timeout_s=15, max_retries=1, retry_backoff_s=1.0),
                "recall_facts": ToolMeta(name="recall_facts", side_effects="read", timeout_s=15, max_retries=1, retry_backoff_s=1.0),
                "forget_fact": ToolMeta(name="forget_fact", side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "update_user_profile": ToolMeta(name="update_user_profile", side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "get_user_profile": ToolMeta(name="get_user_profile", side_effects="read", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            },
        )

        # Register Todo tools
        todo_tools = TodoTools(self.config, data_path)
        if hasattr(todo_tools, "get_function_declarations"):
            decls.extend(todo_tools.get_function_declarations())
        self.tool_bus.register_tool_instance(
            tool_instance=todo_tools,
            tool_meta={
                "todo_view_todo_list": ToolMeta(name="todo_view_todo_list", side_effects="read", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "todo_add_todo_item": ToolMeta(name="todo_add_todo_item", side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "todo_remove_todo_item": ToolMeta(name="todo_remove_todo_item", side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "todo_clear_todo_list": ToolMeta(name="todo_clear_todo_list", side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            },
        )

        # Register Time tools
        time_tools = TimeTools(self.config)
        if hasattr(time_tools, "get_function_declarations"):
            decls.extend(time_tools.get_function_declarations())
        self.tool_bus.register_tool_instance(
            tool_instance=time_tools,
            tool_meta={
                "time_get_current_time": ToolMeta(name="time_get_current_time", side_effects="read", timeout_s=5, max_retries=1, retry_backoff_s=1.0),
                "time_get_time_in_timezone": ToolMeta(name="time_get_time_in_timezone", side_effects="read", timeout_s=5, max_retries=1, retry_backoff_s=1.0),
                "time_calculate_time_difference": ToolMeta(name="time_calculate_time_difference", side_effects="read", timeout_s=5, max_retries=1, retry_backoff_s=1.0),
            },
        )

        # Register Reminder tools
        reminder_manager = ReminderManager(self.config)
        self.reminder_manager = reminder_manager
        if self.system_notifier:
            reminder_manager.set_system_notifier(self.system_notifier)
        reminder_manager.start_checker_thread()
        reminder_tools = ReminderTools(self.config, reminder_manager)
        if hasattr(reminder_tools, "get_function_declarations"):
            decls.extend(reminder_tools.get_function_declarations())
        self.tool_bus.register_tool_instance(
            tool_instance=reminder_tools,
            tool_meta={
                "reminder_set_reminder": ToolMeta(name="reminder_set_reminder", side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "reminder_list_reminders": ToolMeta(name="reminder_list_reminders", side_effects="read", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "reminder_cancel_reminder": ToolMeta(name="reminder_cancel_reminder", side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "reminder_get_reminder_details": ToolMeta(name="reminder_get_reminder_details", side_effects="read", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "reminder_acknowledge_reminder": ToolMeta(name="reminder_acknowledge_reminder", side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "reminder_delete_acknowledged_reminders": ToolMeta(name="reminder_delete_acknowledged_reminders", side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "reminder_set_recurring_reminder": ToolMeta(name="reminder_set_recurring_reminder", side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "reminder_list_recurring_reminders": ToolMeta(name="reminder_list_recurring_reminders", side_effects="read", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "reminder_show_recurring_schedule": ToolMeta(name="reminder_show_recurring_schedule", side_effects="read", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "reminder_pause_recurring_reminder": ToolMeta(name="reminder_pause_recurring_reminder", side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "reminder_resume_recurring_reminder": ToolMeta(name="reminder_resume_recurring_reminder", side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "reminder_stop_recurring_reminder": ToolMeta(name="reminder_stop_recurring_reminder", side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
                "reminder_skip_next_occurrence": ToolMeta(name="reminder_skip_next_occurrence", side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            },
        )

        # Register Smart Notification tools
        smart_notifications = SmartNotificationTools(self.config, data_path)
        smart_notifications.set_reminder_manager(reminder_manager)
        smart_notifications.start_checker_thread()
        if hasattr(smart_notifications, "get_function_declarations"):
            decls.extend(smart_notifications.get_function_declarations())
        self.tool_bus.register_tool_instance(
            tool_instance=smart_notifications,
            tool_meta={
                "smart_notification_add_event": ToolMeta(name="smart_notification_add_event", side_effects="write", timeout_s=15, max_retries=1, retry_backoff_s=1.0),
                "smart_notification_check_notifications": ToolMeta(name="smart_notification_check_notifications", side_effects="read", timeout_s=15, max_retries=1, retry_backoff_s=1.0),
                "smart_notification_respond": ToolMeta(name="smart_notification_respond", side_effects="write", timeout_s=15, max_retries=1, retry_backoff_s=1.0),
                "smart_notification_delete_event": ToolMeta(name="smart_notification_delete_event", side_effects="write", timeout_s=15, max_retries=1, retry_backoff_s=1.0),
                "smart_notification_modify_event": ToolMeta(name="smart_notification_modify_event", side_effects="write", timeout_s=15, max_retries=1, retry_backoff_s=1.0),
                "smart_notification_add_event_from_text": ToolMeta(name="smart_notification_add_event_from_text", side_effects="write", timeout_s=20, max_retries=1, retry_backoff_s=1.0),
            },
        )

        # Register Calendar tools
        calendar_manager = CalendarManager(self.config, data_path)
        self.calendar_manager = calendar_manager
        if self.system_notifier:
            calendar_manager.set_system_notifier(self.system_notifier)
        calendar_manager.start_notifier_thread()
        calendar_tools = CalendarTools(self.config, calendar_manager)
        if hasattr(calendar_tools, "get_function_declarations"):
            decls.extend(calendar_tools.get_function_declarations())
        _cal_tool_meta = {
            "calendar_add_event":            ToolMeta(name="calendar_add_event",            side_effects="write", timeout_s=15, max_retries=1, retry_backoff_s=1.0),
            "calendar_add_birthday":         ToolMeta(name="calendar_add_birthday",         side_effects="write", timeout_s=15, max_retries=1, retry_backoff_s=1.0),
            "calendar_update_event":         ToolMeta(name="calendar_update_event",         side_effects="write", timeout_s=15, max_retries=1, retry_backoff_s=1.0),
            "calendar_delete_event":         ToolMeta(name="calendar_delete_event",         side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            "calendar_get_event":            ToolMeta(name="calendar_get_event",            side_effects="read",  timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            "calendar_list_events":          ToolMeta(name="calendar_list_events",          side_effects="read",  timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            "calendar_search_events":        ToolMeta(name="calendar_search_events",        side_effects="read",  timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            "calendar_view_day":             ToolMeta(name="calendar_view_day",             side_effects="read",  timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            "calendar_view_week":            ToolMeta(name="calendar_view_week",            side_effects="read",  timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            "calendar_view_month":           ToolMeta(name="calendar_view_month",           side_effects="read",  timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            "calendar_get_agenda":           ToolMeta(name="calendar_get_agenda",           side_effects="read",  timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            "calendar_get_upcoming":         ToolMeta(name="calendar_get_upcoming",         side_effects="read",  timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            "calendar_check_conflicts":      ToolMeta(name="calendar_check_conflicts",      side_effects="read",  timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            "calendar_snooze_alert":         ToolMeta(name="calendar_snooze_alert",         side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            "calendar_dismiss_alert":        ToolMeta(name="calendar_dismiss_alert",        side_effects="write", timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            "calendar_list_pending_alerts":  ToolMeta(name="calendar_list_pending_alerts",  side_effects="read",  timeout_s=10, max_retries=1, retry_backoff_s=1.0),
        }
        self.tool_bus.register_tool_instance(
            tool_instance=calendar_tools,
            tool_meta=_cal_tool_meta,
        )

        # Register Vault tools
        vault_manager = VaultManager(self.config)
        self.vault_manager = vault_manager
        vault_tools = VaultTools(self.config, vault_manager)
        if hasattr(vault_tools, "get_function_declarations"):
            decls.extend(vault_tools.get_function_declarations())
        _vault_tool_meta = {
            "vault_setup":                ToolMeta(name="vault_setup",                side_effects="write", timeout_s=30, max_retries=1, retry_backoff_s=1.0),
            "vault_unlock":               ToolMeta(name="vault_unlock",               side_effects="write", timeout_s=30, max_retries=1, retry_backoff_s=1.0),
            "vault_lock":                 ToolMeta(name="vault_lock",                 side_effects="write", timeout_s=5,  max_retries=1, retry_backoff_s=1.0),
            "vault_status":               ToolMeta(name="vault_status",               side_effects="read",  timeout_s=10, max_retries=1, retry_backoff_s=1.0),
            "vault_add_entry":            ToolMeta(name="vault_add_entry",            side_effects="write", timeout_s=30, max_retries=1, retry_backoff_s=1.0),
            "vault_get_entry":            ToolMeta(name="vault_get_entry",            side_effects="read",  timeout_s=15, max_retries=1, retry_backoff_s=1.0),
            "vault_list_entries":         ToolMeta(name="vault_list_entries",         side_effects="read",  timeout_s=15, max_retries=1, retry_backoff_s=1.0),
            "vault_update_entry":         ToolMeta(name="vault_update_entry",         side_effects="write", timeout_s=20, max_retries=1, retry_backoff_s=1.0),
            "vault_delete_entry":         ToolMeta(name="vault_delete_entry",         side_effects="write", timeout_s=15, max_retries=1, retry_backoff_s=1.0),
            "vault_add_backup_codes":     ToolMeta(name="vault_add_backup_codes",     side_effects="write", timeout_s=20, max_retries=1, retry_backoff_s=1.0),
            "vault_get_backup_codes":     ToolMeta(name="vault_get_backup_codes",     side_effects="read",  timeout_s=15, max_retries=1, retry_backoff_s=1.0),
            "vault_run_security_audit":   ToolMeta(name="vault_run_security_audit",   side_effects="read",  timeout_s=30, max_retries=1, retry_backoff_s=1.0),
            "vault_get_security_report":  ToolMeta(name="vault_get_security_report",  side_effects="read",  timeout_s=30, max_retries=1, retry_backoff_s=1.0),
            "vault_store_gmail_key":      ToolMeta(name="vault_store_gmail_key",      side_effects="write", timeout_s=20, max_retries=1, retry_backoff_s=1.0),
            "vault_get_gmail_key":        ToolMeta(name="vault_get_gmail_key",        side_effects="read",  timeout_s=15, max_retries=1, retry_backoff_s=1.0),
        }
        self.tool_bus.register_tool_instance(
            tool_instance=vault_tools,
            tool_meta=_vault_tool_meta,
        )

        # Register Card tools
        card_tools = CardTools(self.config)
        if hasattr(card_tools, "get_function_declarations"):
            decls.extend(card_tools.get_function_declarations())
        self.tool_bus.register_tool_instance(
            tool_instance=card_tools,
            tool_meta={
                "render_card": ToolMeta(name="render_card", side_effects="write", timeout_s=15, max_retries=1, retry_backoff_s=1.0),
            },
        )

        # Rebuild declarations with all tools
        self._tool_declarations = [{"function_declarations": decls}] if decls else []

    # ── Internal Helpers ───────────────────────────────────────────────
    def _create_task(self, *, session_id: str, goal: str) -> None:
        """Create a single task for the goal (Vnext: no planner decomposition)."""
        self.store.add_task(
            session_id=session_id,
            title="Autonomous Goal Execution",
            details=goal,
            risk="medium",
            parent_task_id=None,
        )
        self.store.add_event(
            session_id=session_id,
            type="plan_created",
            payload={"task_count": 1, "mode": "vnext_single_agent"},
        )

    def _parse_controller_response(self, text: str) -> Optional[Dict[str, Any]]:
        s = (text or "").strip()
        if not s:
            return None
        if s.startswith("```"):
            s = s.strip("`")
            if "\n" in s:
                s = s.split("\n", 1)[1]
        try:
            parsed = json.loads(s.strip())
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None

    def _apply_memory_updates(
        self, *, session_id: str, task_id: str, memory_updates: List[Dict[str, Any]]
    ) -> None:
        """Process memory_updates from the controller JSON response via UCM."""
        for upd in memory_updates:
            if not isinstance(upd, dict):
                continue
            key = str(upd.get("key") or "").strip()
            value = str(upd.get("value") or "").strip()
            if not key or not value:
                continue

            # Write to UCM semantic memory (embedded for retrieval)
            content = f"{key}: {value}"
            self.ucm.write_semantic_fact(
                session_id=session_id,
                content=content,
                task_id=task_id,
            )

            # Also write to user profile if it looks like a personal fact
            self.ucm.write_user_profile(key=key, value=value)

            self.store.add_event(
                session_id=session_id,
                type="memory_updated",
                payload={"task_id": task_id, "key": key, "value": value},
            )

    def _get_task(self, task_id: str):
        row = self.store._conn.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
        if not row:
            raise KeyError(task_id)
        return row

    def _verify_write_file(self, args: Dict[str, Any], output: Any) -> Optional[str]:
        if not isinstance(output, dict):
            return "write_file output malformed"
        if output.get("error"):
            return str(output["error"])
        expected = args.get("file_path")
        got = output.get("file_path")
        if expected and got and str(expected) != str(got):
            return "write_file verification mismatch on file_path"
        if output.get("success") is False:
            return "write_file reported unsuccessful write"
        return None

    def _capture_artifacts(
        self,
        *,
        session_id: str,
        task_id: str,
        tool_name: str,
        args: Dict[str, Any],
        output: Any,
    ) -> None:
        self.store.add_artifact(
            session_id=session_id,
            task_id=task_id,
            kind="tool_output",
            uri=None,
            content={"tool_name": tool_name, "args": args, "output": output},
        )
        if isinstance(output, dict):
            path = output.get("file_path")
            if path:
                self.store.add_artifact(
                    session_id=session_id,
                    task_id=task_id,
                    kind="file",
                    uri=str(path),
                    content={"tool_name": tool_name},
                )
