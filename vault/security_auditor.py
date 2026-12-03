"""
AgentBlack Vault — Security Auditor
=====================================
Scores every vault entry 0–100 using PLAIN (unencrypted) fields only.
No decryption, no PIN needed for the standard audit.

Full password-reuse check requires decryption — only runs when explicitly
requested by the user via vault_run_security_audit().

Score tiers:
  🟢  80–100  Secure
  🟡  50–79   Needs Attention
  🔴  0–49    LOW SECURITY  → fires SystemNotifier alert on vault unlock
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("agent_black.vault.auditor")

# ── Scoring weights ───────────────────────────────────────────────────────────
_DEDUCTIONS: Dict[str, int] = {
    "no_recovery_email":  30,
    "no_backup_codes":    25,
    "no_2fa":             20,
    "no_phone":           15,
    "weak_password":      20,   # requires decryption
    "password_reused":    20,   # requires decryption, applied per reuse pair
    "no_notes":            5,
}

_SCORE_MAX = 100


def _tier(score: int) -> str:
    if score >= 80:
        return "🟢 Secure"
    if score >= 50:
        return "🟡 Needs Attention"
    return "🔴 LOW SECURITY"


class SecurityAuditor:
    """Static auditing methods — no instance state needed."""

    # ── Plain-field audit (fast, no PIN) ────────────────────────────────

    @staticmethod
    def audit_entry(entry: Dict[str, Any]) -> Tuple[int, List[str]]:
        """
        Audit one entry using PLAIN boolean flag fields.
        Returns (score, list_of_issue_strings).

        Called automatically on add_entry() and update_entry() — no PIN needed.
        """
        score = _SCORE_MAX
        issues: List[str] = []

        if not entry.get("has_recovery_email"):
            score -= _DEDUCTIONS["no_recovery_email"]
            issues.append(f"No recovery email set  (-{_DEDUCTIONS['no_recovery_email']})")

        if not entry.get("has_backup_codes"):
            score -= _DEDUCTIONS["no_backup_codes"]
            issues.append(f"No backup codes stored  (-{_DEDUCTIONS['no_backup_codes']})")

        if not entry.get("has_2fa"):
            score -= _DEDUCTIONS["no_2fa"]
            issues.append(f"2FA not enabled  (-{_DEDUCTIONS['no_2fa']})")

        if not entry.get("has_phone"):
            score -= _DEDUCTIONS["no_phone"]
            issues.append(f"No phone number linked  (-{_DEDUCTIONS['no_phone']})")

        if not entry.get("notes", "").strip():
            score -= _DEDUCTIONS["no_notes"]
            issues.append(f"No notes/context stored  (-{_DEDUCTIONS['no_notes']})")

        return max(0, score), issues

    # ── Password-strength audit (requires decrypted password) ────────────

    @staticmethod
    def audit_with_password(
        entry: Dict[str, Any], password: str
    ) -> Tuple[int, List[str]]:
        """
        Full audit including password length check.
        Requires the decrypted password — call only during explicit user request.
        """
        score, issues = SecurityAuditor.audit_entry(entry)

        if password and len(password) < 12:
            score -= _DEDUCTIONS["weak_password"]
            issues.append(
                f"Password too short: {len(password)} chars (min 12)  "
                f"(-{_DEDUCTIONS['weak_password']})"
            )

        return max(0, score), issues

    # ── Bulk audit ───────────────────────────────────────────────────────

    @staticmethod
    def audit_all(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Audit all entries. Returns a list of result dicts sorted worst-first.
        """
        results = []
        for entry in entries:
            score, issues = SecurityAuditor.audit_entry(entry)
            results.append({
                "id": entry.get("id"),
                "name": entry.get("name"),
                "platform": entry.get("platform"),
                "email": entry.get("email"),
                "category": entry.get("category"),
                "score": score,
                "tier": _tier(score),
                "issues": issues,
            })
        results.sort(key=lambda x: x["score"])
        return results

    # ── Password reuse detection ─────────────────────────────────────────

    @staticmethod
    def check_reuse(
        entries_with_passwords: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Detect reused passwords across accounts.

        Input: list of dicts with keys 'id', 'name', 'password' (decrypted).
        Returns: list of collision dicts — empty if no reuse found.
        """
        seen: Dict[str, str] = {}   # sha256_hash → account name
        reuse: List[Dict[str, Any]] = []

        for entry in entries_with_passwords:
            pw = entry.get("password", "")
            if not pw:
                continue
            pw_hash = hashlib.sha256(pw.encode("utf-8")).hexdigest()
            if pw_hash in seen:
                reuse.append({
                    "account_1": seen[pw_hash],
                    "account_2": entry["name"],
                    "issue": "Same password reused across two accounts  (-20 each)",
                })
            else:
                seen[pw_hash] = entry["name"]

        return reuse

    # ── Report generation ────────────────────────────────────────────────

    @staticmethod
    def generate_report(
        results: List[Dict[str, Any]],
        reuse_pairs: Optional[List[Dict[str, Any]]] = None,
    ) -> str:
        """Generate a human-readable security report string."""
        total = len(results)
        secure = sum(1 for r in results if r["score"] >= 80)
        attention = sum(1 for r in results if 50 <= r["score"] < 80)
        low = sum(1 for r in results if r["score"] < 50)

        lines = [
            "─" * 60,
            "  AgentBlack Vault — Security Report",
            "─" * 60,
            f"  Total accounts   : {total}",
            f"  🟢 Secure        : {secure}",
            f"  🟡 Needs Attention: {attention}",
            f"  🔴 LOW SECURITY  : {low}",
            "─" * 60,
        ]

        if low > 0:
            lines.append("\n🔴 LOW SECURITY ACCOUNTS (score < 50):")
            lines.append(f"  {'Account':<22} {'Email':<28} {'Score':<7} Issues")
            lines.append("  " + "─" * 80)
            for r in (x for x in results if x["score"] < 50):
                lines.append(
                    f"  {r['name']:<22} {r['email']:<28} {r['score']:<7} "
                    + "; ".join(r["issues"])
                )

        if attention > 0:
            lines.append("\n🟡 NEEDS ATTENTION (50–79):")
            for r in (x for x in results if 50 <= x["score"] < 80):
                lines.append(
                    f"  • {r['name']} ({r['email']}) — {r['score']}/100 — "
                    + "; ".join(r["issues"])
                )

        if reuse_pairs:
            lines.append(f"\n⚠️  PASSWORD REUSE DETECTED ({len(reuse_pairs)} pair(s)):")
            for pair in reuse_pairs:
                lines.append(f"  • {pair['account_1']}  ↔  {pair['account_2']}")
            lines.append("  → Change at least one password immediately.")

        if secure == total and not reuse_pairs:
            lines.append("\n✅ All accounts are secure. Great job!")

        lines.append("─" * 60)
        return "\n".join(lines)
