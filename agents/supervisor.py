from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class SupervisionDecision:
    continue_run: bool
    reason: str
    require_human: bool = False


class SupervisorAgent:
    """
    MVP supervisor is rule-based. It can be upgraded to an LLM-driven agent later.
    """

    def decide(
        self,
        *,
        repeated_failures: int,
        max_failures: int,
        session_status: str,
    ) -> SupervisionDecision:
        if session_status in ("cancelled", "paused", "completed"):
            return SupervisionDecision(continue_run=False, reason=f"session_status={session_status}", require_human=False)
        if repeated_failures >= max_failures:
            return SupervisionDecision(
                continue_run=False,
                reason=f"too_many_failures ({repeated_failures}/{max_failures})",
                require_human=True,
            )
        return SupervisionDecision(continue_run=True, reason="ok", require_human=False)

