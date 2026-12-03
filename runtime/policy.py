from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional


@dataclass(frozen=True)
class RuntimePolicy:
    max_session_seconds: Optional[int] = None
    max_repeated_failures_per_task: int = 5
    heartbeat_interval_s: int = 10
    max_repeated_tool_signature: int = 8

    # Human approval gates
    require_approval_for_shell: bool = True
    require_approval_for_delete: bool = True


DEFAULT_POLICY = RuntimePolicy()


def policy_from_config(config: Dict[str, Any]) -> RuntimePolicy:
    """
    Allows switching between supervised and fully-autonomous modes by config/env.
    Defaults remain safe.
    """
    def _get_int(k: str, default: int) -> int:
        try:
            return int(config.get(k, default))
        except Exception:
            return default

    def _get_bool(k: str, default: bool) -> bool:
        v = config.get(k, default)
        if isinstance(v, bool):
            return v
        if isinstance(v, str):
            return v.strip().lower() in ("1", "true", "t", "yes", "y")
        return bool(v)

    return RuntimePolicy(
        max_session_seconds=config.get("max_session_seconds", DEFAULT_POLICY.max_session_seconds),
        max_repeated_failures_per_task=_get_int("max_repeated_failures_per_task", DEFAULT_POLICY.max_repeated_failures_per_task),
        heartbeat_interval_s=_get_int("heartbeat_interval_s", DEFAULT_POLICY.heartbeat_interval_s),
        max_repeated_tool_signature=_get_int("max_repeated_tool_signature", DEFAULT_POLICY.max_repeated_tool_signature),
        require_approval_for_shell=_get_bool("require_approval_for_shell", DEFAULT_POLICY.require_approval_for_shell),
        require_approval_for_delete=_get_bool("require_approval_for_delete", DEFAULT_POLICY.require_approval_for_delete),
    )

