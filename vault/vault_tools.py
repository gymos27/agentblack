"""
AgentBlack Vault — LLM-Callable Tools (14 tools + vault_setup)
===============================================================
All tools registered on the Tool Bus via get_function_declarations().

Auto-lock rule:
  Every tool that calls vault_unlock() internally should be followed
  immediately by vault_lock(). The system prompt enforces this on the LLM.
  Tools that use the machine key (Gmail API) do NOT require unlock/lock.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from vault.vault_manager import (
    VaultFirebaseError,
    VaultLockedError,
    VaultManager,
    VaultNotSetupError,
)
from vault.security_auditor import SecurityAuditor

logger = logging.getLogger("agent_black.vault.tools")


class VaultTools:

    def __init__(self, config: Dict[str, Any], vault_manager: VaultManager) -> None:
        self.config = config
        self._vm = vault_manager

    def _safe(self, fn, *args, **kwargs) -> Dict[str, Any]:
        """Wrap any vault call with clean error surfacing."""
        try:
            return fn(*args, **kwargs)
        except VaultNotSetupError as exc:
            return {"success": False, "error": f"Vault not set up: {exc}"}
        except VaultLockedError as exc:
            return {
                "success": False,
                "error": str(exc),
                "action_required": "Ask the user for their 16-character PIN to unlock the vault.",
            }
        except VaultFirebaseError as exc:
            return {
                "success": False,
                "error": str(exc),
                "action_required": (
                    "Vault backend is not ready. "
                    "Check SUPABASE_URL / SUPABASE_KEY in .env and ensure "
                    "vault/supabase_schema.sql has been executed."
                ),
            }
        except Exception as exc:
            logger.error("Vault tool error: %s", exc, exc_info=True)
            return {"success": False, "error": str(exc)}

    # ── Vault session ────────────────────────────────────────────────────

    def vault_setup(self, pin: str) -> Dict[str, Any]:
        """First-time vault setup. Stores PIN hash and salt in Firebase."""
        return self._safe(self._vm.setup_vault, pin)

    def vault_unlock(self, pin: str) -> Dict[str, Any]:
        """Unlock the vault with PIN to access passwords and phone numbers."""
        return self._safe(self._vm.unlock, pin)

    def vault_lock(self) -> Dict[str, Any]:
        """Immediately lock vault and wipe PIN key from memory."""
        return self._vm.lock()

    def vault_status(self) -> Dict[str, Any]:
        """Get vault status: locked/unlocked, setup state, entry count."""
        return self._vm.status()

    # ── Credential CRUD ──────────────────────────────────────────────────

    def vault_add_entry(
        self,
        name: str,
        category: str,
        platform: str,
        email: str = "",
        username: str = "",
        password: str = "",
        recovery_email: str = "",
        phone_number: str = "",
        has_2fa: bool = False,
        notes: str = "",
    ) -> Dict[str, Any]:
        """
        Add a new account to the vault.
        Email, username, recovery_email stored plain (always visible).
        Password and phone_number encrypted (require PIN).
        Always ask the user: has_2fa, recovery_email, backup codes — before calling.
        """
        return self._safe(
            self._vm.add_entry,
            name=name,
            category=category,
            platform=platform,
            email=email,
            username=username,
            password=password,
            recovery_email=recovery_email,
            phone_number=phone_number,
            has_2fa=has_2fa,
            notes=notes,
        )

    def vault_get_entry(self, query: str) -> Dict[str, Any]:
        """
        Retrieve an entry by name, platform, or email.
        Email is always shown. Password requires vault to be unlocked.
        """
        return self._safe(self._vm.get_entry, query)

    def vault_list_entries(self, category: str = "") -> Dict[str, Any]:
        """
        List all vault entries showing email (plain), platform, 2FA, security score.
        Passwords are NEVER shown in list view — use vault_get_entry for a specific entry.
        """
        return self._safe(self._vm.list_entries, category=category or None)

    def vault_update_entry(
        self, entry_id: str, field: str, new_value: str
    ) -> Dict[str, Any]:
        """
        Update one field of an entry.
        Plain fields (email, name, etc.) update without PIN.
        Sensitive fields (password, phone_number, backup_codes) require unlock first.
        """
        return self._safe(self._vm.update_entry, entry_id, field, new_value)

    def vault_delete_entry(self, entry_id: str) -> Dict[str, Any]:
        """Permanently delete a vault entry. Cannot be undone."""
        return self._safe(self._vm.delete_entry, entry_id)

    def vault_add_backup_codes(
        self, entry_id: str, codes: List[str]
    ) -> Dict[str, Any]:
        """Store backup/recovery codes for an entry. Requires vault unlock."""
        return self._safe(self._vm.add_backup_codes, entry_id, codes)

    def vault_get_backup_codes(self, entry_id: str) -> Dict[str, Any]:
        """Retrieve decrypted backup codes for an entry. Requires vault unlock."""
        return self._safe(self._vm.get_backup_codes, entry_id)

    # ── Security ─────────────────────────────────────────────────────────

    def vault_run_security_audit(self) -> Dict[str, Any]:
        """
        Audit all vault entries using plain fields (no PIN needed).
        Returns scored results sorted worst-first.
        Call this when the user asks about their account security.
        """
        try:
            entries = self._vm.list_raw_entries()
            results = SecurityAuditor.audit_all(entries)

            low = sum(1 for r in results if r["score"] < 50)
            attention = sum(1 for r in results if 50 <= r["score"] < 80)
            secure = sum(1 for r in results if r["score"] >= 80)

            return {
                "success": True,
                "total": len(results),
                "secure": secure,
                "needs_attention": attention,
                "low_security": low,
                "results": results,
            }
        except Exception as exc:
            return self._safe(lambda: (_ for _ in ()).throw(exc))  # re-raise through _safe

    def vault_get_security_report(self) -> Dict[str, Any]:
        """Generate a formatted, human-readable security report for all entries."""
        audit = self.vault_run_security_audit()
        if not audit.get("success"):
            return audit

        report = SecurityAuditor.generate_report(audit["results"])
        return {
            "success": True,
            "report": report,
            "summary": {
                "total": audit["total"],
                "secure": audit["secure"],
                "needs_attention": audit["needs_attention"],
                "low_security": audit["low_security"],
            },
        }

    # ── Gmail API (machine key — no PIN needed) ───────────────────────────

    def vault_store_gmail_key(self, entry_id: str, api_key: str) -> Dict[str, Any]:
        """
        Store a Gmail API key for a vault entry.
        Encrypted with machine key — NO PIN required for agent to read it later.
        The agent can manage this Gmail account automatically without asking for PIN.
        """
        return self._safe(self._vm.store_gmail_api_key, entry_id, api_key)

    def vault_get_gmail_key(self, entry_id: str) -> Dict[str, Any]:
        """
        Retrieve Gmail API key (machine key — no PIN needed).
        Internal use by GmailManager — do not display the key to the user.
        """
        return self._safe(self._vm.get_gmail_api_key, entry_id)

    # ── Function declarations ─────────────────────────────────────────────

    def get_function_declarations(self) -> List[Dict[str, Any]]:  # noqa: C901
        return [
            {
                "name": "vault_setup",
                "description": (
                    "First-time vault creation. Generate an encrypted vault secured with "
                    "the user's PIN. Only call once — if vault already exists, use vault_unlock. "
                    "PIN format: exactly 16 characters, must contain exactly 15 digits and 1 symbol "
                    "from: ! @ # $ % ^ & * _ - + =. Symbol can be in any position."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "pin": {
                            "type": "STRING",
                            "description": "16-character PIN: 15 digits + 1 symbol, symbol can be anywhere",
                        }
                    },
                    "required": ["pin"],
                },
            },
            {
                "name": "vault_unlock",
                "description": (
                    "Unlock the vault with the user's 16-character PIN to access passwords "
                    "and phone numbers. ALWAYS call vault_lock() immediately after the vault "
                    "operation is complete. Do NOT leave the vault unlocked."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "pin": {"type": "STRING", "description": "User's 16-character PIN"}
                    },
                    "required": ["pin"],
                },
            },
            {
                "name": "vault_lock",
                "description": (
                    "Immediately lock the vault and wipe the PIN key from memory. "
                    "ALWAYS call this right after any operation that required unlock. "
                    "Call this BEFORE composing your final response to the user."
                ),
                "parameters": {"type": "OBJECT", "properties": {}},
            },
            {
                "name": "vault_status",
                "description": "Check if vault is locked/unlocked, whether it is set up, and entry count.",
                "parameters": {"type": "OBJECT", "properties": {}},
            },
            {
                "name": "vault_add_entry",
                "description": (
                    "Add a new account credential to the vault. "
                    "Email, username, and recovery_email are stored PLAIN — always visible to agent. "
                    "Password and phone_number are PIN-encrypted — require unlock. "
                    "ALWAYS ask the user before calling: (1) Does this account have 2FA? "
                    "(2) What is the recovery/backup email? (3) Do they have backup codes? "
                    "Account passwords have NO format restrictions — any characters, any positions."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "name": {
                            "type": "STRING",
                            "description": "Human label, e.g. 'Gmail Main', 'Instagram Personal'",
                        },
                        "category": {
                            "type": "STRING",
                            "enum": ["email", "social", "banking", "other"],
                        },
                        "platform": {
                            "type": "STRING",
                            "description": "Platform, e.g. 'gmail', 'instagram', 'twitter', 'yahoo'",
                        },
                        "email": {
                            "type": "STRING",
                            "description": "Email address (stored plain, always visible to agent)",
                        },
                        "username": {
                            "type": "STRING",
                            "description": "Username if different from email (stored plain)",
                        },
                        "password": {
                            "type": "STRING",
                            "description": (
                                "Account password (PIN-encrypted). "
                                "Any format — symbols, digits, letters, any position."
                            ),
                        },
                        "recovery_email": {
                            "type": "STRING",
                            "description": "Backup/recovery email for this account (stored plain)",
                        },
                        "phone_number": {
                            "type": "STRING",
                            "description": "Phone number linked to account (PIN-encrypted)",
                        },
                        "has_2fa": {
                            "type": "BOOLEAN",
                            "description": "Whether 2FA is enabled — ask user explicitly",
                        },
                        "notes": {
                            "type": "STRING",
                            "description": "Any context notes about this account (stored plain)",
                        },
                    },
                    "required": ["name", "category", "platform"],
                },
            },
            {
                "name": "vault_get_entry",
                "description": (
                    "Retrieve a vault entry by name, platform, or email. "
                    "Email is always shown. To show password, unlock vault first. "
                    "Lock vault immediately after showing sensitive data."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "query": {
                            "type": "STRING",
                            "description": "Search: account name, platform, or email address",
                        }
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "vault_list_entries",
                "description": (
                    "List all vault entries. Shows name, email (plain), platform, 2FA, score. "
                    "Passwords are NEVER shown in list view."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "category": {
                            "type": "STRING",
                            "description": "Filter: email, social, banking, other. Leave empty for all.",
                        }
                    },
                },
            },
            {
                "name": "vault_update_entry",
                "description": (
                    "Update one field of an existing vault entry. "
                    "Plain fields update without PIN. "
                    "Sensitive fields (password, phone_number, backup_codes) require unlock."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "entry_id": {"type": "STRING"},
                        "field": {
                            "type": "STRING",
                            "description": (
                                "Field to update: name, email, username, recovery_email, "
                                "password, phone_number, has_2fa, notes, backup_codes"
                            ),
                        },
                        "new_value": {"type": "STRING"},
                    },
                    "required": ["entry_id", "field", "new_value"],
                },
            },
            {
                "name": "vault_delete_entry",
                "description": "Permanently delete a vault entry. Cannot be undone.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "entry_id": {"type": "STRING", "description": "Entry ID to delete"}
                    },
                    "required": ["entry_id"],
                },
            },
            {
                "name": "vault_add_backup_codes",
                "description": "Store backup/recovery codes for an account. Requires vault unlock.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "entry_id": {"type": "STRING"},
                        "codes": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"},
                            "description": "List of backup code strings",
                        },
                    },
                    "required": ["entry_id", "codes"],
                },
            },
            {
                "name": "vault_get_backup_codes",
                "description": "Retrieve decrypted backup codes for an account. Requires vault unlock.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {"entry_id": {"type": "STRING"}},
                    "required": ["entry_id"],
                },
            },
            {
                "name": "vault_run_security_audit",
                "description": (
                    "Audit all vault entries for security issues. No PIN needed. "
                    "Returns scores (0–100) and issue lists, sorted worst-first."
                ),
                "parameters": {"type": "OBJECT", "properties": {}},
            },
            {
                "name": "vault_get_security_report",
                "description": "Generate a formatted human-readable security report for all vault entries.",
                "parameters": {"type": "OBJECT", "properties": {}},
            },
            {
                "name": "vault_store_gmail_key",
                "description": (
                    "Store a Gmail API key for a vault entry. "
                    "Encrypted with machine key — agent can access Gmail AUTOMATICALLY "
                    "without asking user for PIN on every Gmail operation."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "entry_id": {
                            "type": "STRING",
                            "description": "Vault entry ID for this Gmail account",
                        },
                        "api_key": {
                            "type": "STRING",
                            "description": (
                                "Gmail API credentials — either an API key string "
                                "or a JSON string of OAuth2 credentials"
                            ),
                        },
                    },
                    "required": ["entry_id", "api_key"],
                },
            },
            {
                "name": "vault_get_gmail_key",
                "description": (
                    "Retrieve Gmail API key using machine key (no PIN needed). "
                    "For internal agent use. Do not display the key to the user."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {"entry_id": {"type": "STRING"}},
                    "required": ["entry_id"],
                },
            },
        ]
