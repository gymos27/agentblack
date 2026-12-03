from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from runtime.policy import RuntimePolicy
from runtime.state_store import StateStore

logger = logging.getLogger("agent_black.runtime.tool_bus")


@dataclass(frozen=True)
class ToolMeta:
    name: str
    side_effects: str  # "read" | "write" | "danger"
    timeout_s: int = 30
    max_retries: int = 0
    retry_backoff_s: float = 1.0
    verifier: Optional[Callable[[Dict[str, Any], Any], Optional[str]]] = None


class ToolBus:
    """
    Normalizes tool registration and execution.
    Integrates with StateStore for audit logs and supports approval gates.
    """

    def __init__(self, *, store: StateStore, policy: RuntimePolicy) -> None:
        self._store = store
        self._policy = policy
        self._functions: Dict[str, Callable[..., Any]] = {}
        self._meta: Dict[str, ToolMeta] = {}

    def register_tool_instance(self, *, tool_instance: Any, tool_meta: Dict[str, ToolMeta]) -> None:
        """
        Registers methods from a vNext tool module based on its declarations.
        tool_meta maps function name -> ToolMeta.
        """
        if not hasattr(tool_instance, "get_function_declarations"):
            return
        for decl in tool_instance.get_function_declarations():
            fname = decl.get("name")
            if not fname:
                continue
            if hasattr(tool_instance, fname):
                self._functions[fname] = getattr(tool_instance, fname)
            else:
                # Common legacy style: toolname_method
                if "_" in fname:
                    maybe = fname.split("_", 1)[-1]
                    if hasattr(tool_instance, maybe):
                        self._functions[fname] = getattr(tool_instance, maybe)
            if fname not in self._functions:
                continue
            self._meta[fname] = tool_meta.get(fname) or ToolMeta(name=fname, side_effects="read")

    def tool_declarations_for_llm(self) -> List[Dict[str, Any]]:
        decls: List[Dict[str, Any]] = []
        for name, fn in self._functions.items():
            # Declarations come from the original tool modules; we keep them there.
            # This bus is only for execution; the orchestrator passes declarations separately.
            pass
        return decls

    def needs_approval(self, tool_name: str, args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        meta = self._meta.get(tool_name)
        if not meta:
            return {"reason": "Unknown tool"}
            
        # Specific policy overrides bypass the general danger check if explicitly allowed
        if tool_name == "run_terminal_command":
            if self._policy.require_approval_for_shell:
                return {"reason": "Shell commands require approval", "tool": tool_name, "args": args}
            return None
            
        if tool_name == "delete_file":
            if self._policy.require_approval_for_delete:
                return {"reason": "Delete requires approval", "tool": tool_name, "args": args}
            return None

        if meta.side_effects == "danger":
            return {"reason": "Dangerous tool requires approval", "tool": tool_name, "args": args}
            
        return None

    def execute(
        self,
        *,
        session_id: str,
        task_id: str,
        tool_name: str,
        args: Dict[str, Any],
    ) -> Any:
        if tool_name not in self._functions:
            return {"error": f"Tool not registered: {tool_name}"}

        approval_req = self.needs_approval(tool_name, args)
        if approval_req:
            approval_id = self._store.request_approval(
                session_id=session_id,
                task_id=task_id,
                kind="tool",
                request=approval_req,
            )
            self._store.set_task_status(task_id, "needs_approval")
            return {"error": "approval_required", "approval_id": approval_id, "request": approval_req}

        tcid = self._store.start_tool_call(
            session_id=session_id, task_id=task_id, tool_name=tool_name, args=args
        )
        started = time.time()
        meta = self._meta.get(tool_name) or ToolMeta(name=tool_name, side_effects="read")
        attempts = 0
        last_error: Optional[str] = None
        out: Any = None

        while attempts <= meta.max_retries:
            attempts += 1
            try:
                out = self._run_with_timeout(self._functions[tool_name], args, timeout_s=meta.timeout_s)
                verify_error = self._verify(meta, args, out)
                if verify_error:
                    raise RuntimeError(verify_error)
                self._store.finish_tool_call(tool_call_id=tcid, status="succeeded", output={"attempts": attempts, "result": out})
                return out
            except Exception as e:
                last_error = str(e)
                logger.warning("Tool %s attempt %s failed: %s", tool_name, attempts, last_error)
                if attempts <= meta.max_retries:
                    time.sleep(max(0.0, meta.retry_backoff_s) * attempts)

        self._store.finish_tool_call(
            tool_call_id=tcid,
            status="failed",
            output={"attempts": attempts, "error": last_error or "unknown"},
        )
        logger.exception("Tool failed after retries: %s", tool_name)
        elapsed = time.time() - started
        logger.info("Tool %s finished in %.2fs", tool_name, elapsed)
        return {"error": last_error or "tool_failed", "attempts": attempts}

    def _run_with_timeout(self, func: Callable[..., Any], args: Dict[str, Any], timeout_s: int) -> Any:
        with ThreadPoolExecutor(max_workers=1) as executor:
            fut = executor.submit(func, **args)
            try:
                return fut.result(timeout=timeout_s)
            except FutureTimeoutError:
                fut.cancel()
                raise TimeoutError(f"tool_timeout after {timeout_s}s")

    def _verify(self, meta: ToolMeta, args: Dict[str, Any], output: Any) -> Optional[str]:
        if not meta.verifier:
            return None
        return meta.verifier(args, output)

