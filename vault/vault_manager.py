"""
AgentBlack Vault — Cloud Vault Manager (Supabase / Firebase)
============================================================
Two-tier encryption model:

  PIN key:      User types 16-char PIN -> decrypts passwords, phone, backup codes.
                Cleared from memory immediately after every response turn.

  Machine key:  Derived from VAULT_MACHINE_SECRET env var.
                Decrypts Gmail API keys — no PIN prompt needed.
                The agent can use Gmail automatically.

Field visibility rules:
  ALWAYS PLAIN  (agent reads without PIN):
    name, category, platform, email, username, recovery_email,
    has_2fa, has_recovery_email, has_backup_codes, has_phone,
    has_gmail_api, notes, security_score

  PIN-ENCRYPTED  (require user to unlock):
    password_enc, phone_enc, backup_codes_enc

  MACHINE-ENCRYPTED  (no PIN — agent auto-access):
    gmail_api_key_enc
"""

from __future__ import annotations

import base64
import json
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import requests

from vault.vault_crypto import (
    decrypt,
    derive_machine_key,
    derive_pin_key,
    encrypt,
    generate_salt,
    hash_pin_for_verification,
    validate_pin_format,
    verify_pin,
)

logger = logging.getLogger("agent_black.vault.manager")

_PIN_FIELDS: Dict[str, str] = {
    "password": "password_enc",
    "phone_number": "phone_enc",
}

_PLAIN_FIELDS = frozenset({
    "name",
    "email",
    "username",
    "recovery_email",
    "has_2fa",
    "notes",
})


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── Custom exceptions ────────────────────────────────────────────────────────

class VaultNotSetupError(Exception):
    """Raised when the vault hasn't been initialised yet."""


class VaultLockedError(Exception):
    """Raised when PIN-protected data is accessed while vault is locked."""


class VaultFirebaseError(Exception):
    """Raised when the cloud vault backend is not configured or unreachable."""


# ── Vault Manager ────────────────────────────────────────────────────────────

class VaultManager:
    """
    Core vault manager supporting Supabase REST (preferred) and Firebase Firestore.

    Lifecycle:
      1. __init__  -> connects cloud backend, derives machine key, loads meta.
      2. setup_vault(pin)  -> first-time setup; stores salt + PIN hash.
      3. unlock(pin)  -> derives PIN key, stores in _pin_key.
      4. <vault operations>
      5. lock()  -> wipes _pin_key immediately.
    """

    _USER_KEY = "primary_user"

    def __init__(self, config: Dict[str, Any]) -> None:
        self.config = config
        self._pin_key: Optional[bytes] = None
        self._machine_key: bytes = derive_machine_key()
        self._salt: Optional[bytes] = None
        self._pin_hash: Optional[str] = None
        self._is_locked: bool = True
        self._is_setup: bool = False

        # Backend state
        self._backend: Optional[str] = None  # "supabase" | "firebase" | None
        self._supabase_url: str = ""
        self._supabase_key: str = ""
        self._supabase_schema_missing: bool = False
        self._supabase_auth_error: str = ""

        # Firebase references (fallback if Supabase is not configured)
        self._db = None
        self._vault_ref = None

        self._init_backend()

    # ── Backend init ─────────────────────────────────────────────────────

    def _init_backend(self) -> None:
        sb_url = (self.config.get("supabase_url") or os.getenv("SUPABASE_URL", "")).strip().rstrip("/")
        sb_key = (
            self.config.get("supabase_key")
            or os.getenv("SUPABASE_SECRET_KEY", "")
            or os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
            or os.getenv("SUPABASE_KEY", "")
        ).strip()

        if sb_url and sb_key:
            self._init_supabase(sb_url, sb_key)
            return

        self._init_firebase()

    def _init_supabase(self, sb_url: str, sb_key: str) -> None:
        self._supabase_url = sb_url
        self._supabase_key = sb_key
        self._backend = "supabase"
        self._load_vault_meta()
        if not self._supabase_schema_missing and not self._supabase_auth_error:
            logger.info("Vault: Supabase REST backend connected (%s).", sb_url)

    def _sb_headers(self, prefer: Optional[str] = None) -> Dict[str, str]:
        headers = {
            "apikey": self._supabase_key,
            "Authorization": f"Bearer {self._supabase_key}",
            "Content-Type": "application/json",
        }
        if prefer:
            headers["Prefer"] = prefer
        return headers

    def _sb_request(
        self,
        method: str,
        table: str,
        *,
        params: Optional[Dict[str, str]] = None,
        json_body: Any = None,
        prefer: Optional[str] = None,
    ) -> requests.Response:
        url = f"{self._supabase_url}/rest/v1/{table}"
        resp = requests.request(
            method=method,
            url=url,
            headers=self._sb_headers(prefer=prefer),
            params=params,
            json=json_body,
            timeout=15,
        )
        if resp.status_code in (401, 403):
            self._supabase_auth_error = resp.text
            raise VaultFirebaseError(
                f"Supabase authorization failed ({resp.status_code}). "
                "Add SUPABASE_SECRET_KEY (sb_secret_...) to .env or verify RLS policies."
            )
        if resp.status_code == 404 or "PGRST205" in resp.text or "42P01" in resp.text:
            self._supabase_schema_missing = True
            raise VaultFirebaseError(
                "Supabase tables 'vault_meta' / 'vault_entries' do not exist yet. "
                "Run vault/supabase_schema.sql in your Supabase SQL Editor."
            )
        if not resp.ok:
            raise VaultFirebaseError(f"Supabase error ({resp.status_code}): {resp.text}")
        self._supabase_schema_missing = False
        self._supabase_auth_error = ""
        return resp

    def _init_firebase(self) -> None:
        sa_path = self.config.get("firebase_service_account_path", "")
        project_id = self.config.get("firebase_project_id", "")

        if not sa_path:
            logger.warning("Vault: Neither SUPABASE_URL/KEY nor FIREBASE_SERVICE_ACCOUNT_PATH is set — vault disabled.")
            return

        if not os.path.exists(sa_path):
            logger.warning("Vault: Firebase service account file not found at: %s", sa_path)
            return

        try:
            import firebase_admin
            from firebase_admin import credentials, firestore as _fs

            if not firebase_admin._apps:
                cred = credentials.Certificate(sa_path)
                opts = {"projectId": project_id} if project_id else {}
                firebase_admin.initialize_app(cred, opts)

            self._db = _fs.client()
            self._vault_ref = self._db.collection("vault").document(self._USER_KEY)
            self._backend = "firebase"
            self._load_vault_meta()
            logger.info("Vault: Firebase Firestore connected.")
        except ImportError:
            logger.error("Vault: firebase-admin not installed. Run: pip install firebase-admin")
        except Exception as exc:
            logger.error("Vault: Firebase init error — %s", exc)

    def _load_vault_meta(self) -> None:
        try:
            if self._backend == "supabase":
                resp = self._sb_request(
                    "GET",
                    "vault_meta",
                    params={"id": f"eq.{self._USER_KEY}", "select": "*"},
                )
                rows = resp.json()
                if rows:
                    data = rows[0]
                    self._salt = base64.b64decode(data["salt_b64"])
                    self._pin_hash = data["pin_hash"]
                    self._is_setup = True
                    logger.info("Vault: Supabase meta loaded — vault is set up.")
                else:
                    self._is_setup = False
                    logger.info("Vault: Supabase connected, not set up yet. Call vault_setup first.")
                return

            if self._backend == "firebase" and self._vault_ref is not None:
                doc = self._vault_ref.collection("meta").document("setup").get()
                if doc.exists:
                    data = doc.to_dict()
                    self._salt = base64.b64decode(data["salt_b64"])
                    self._pin_hash = data["pin_hash"]
                    self._is_setup = True
                    logger.info("Vault: Meta loaded — vault is set up.")
                else:
                    self._is_setup = False
                    logger.info("Vault: Not set up yet. Call vault_setup first.")
        except VaultFirebaseError as exc:
            logger.warning("Vault: %s", exc)
        except Exception as exc:
            logger.error("Vault: Error loading meta — %s", exc)

    # ── Storage primitives ───────────────────────────────────────────────

    def _save_meta_record(self, record: Dict[str, Any]) -> None:
        if self._backend == "supabase":
            payload = {"id": self._USER_KEY, **record}
            self._sb_request(
                "POST",
                "vault_meta",
                json_body=payload,
                prefer="resolution=merge-duplicates,return=minimal",
            )
            return
        self._vault_ref.collection("meta").document("setup").set(record)

    def _insert_entry_record(self, entry: Dict[str, Any]) -> None:
        if self._backend == "supabase":
            payload = {"user_key": self._USER_KEY, **entry}
            self._sb_request("POST", "vault_entries", json_body=payload, prefer="return=minimal")
            return
        self._vault_ref.collection("entries").document(entry["id"]).set(entry)

    def _update_entry_record(self, entry_id: str, updates: Dict[str, Any]) -> None:
        if self._backend == "supabase":
            self._sb_request(
                "PATCH",
                "vault_entries",
                params={"id": f"eq.{entry_id}"},
                json_body=updates,
                prefer="return=minimal",
            )
            return
        self._vault_ref.collection("entries").document(entry_id).update(updates)

    def _get_entry_record(self, entry_id: str) -> Optional[Dict[str, Any]]:
        if self._backend == "supabase":
            resp = self._sb_request(
                "GET",
                "vault_entries",
                params={"id": f"eq.{entry_id}", "select": "*"},
            )
            rows = resp.json()
            return rows[0] if rows else None
        doc = self._vault_ref.collection("entries").document(entry_id).get()
        return doc.to_dict() if doc.exists else None

    def _delete_entry_record(self, entry_id: str) -> None:
        if self._backend == "supabase":
            self._sb_request("DELETE", "vault_entries", params={"id": f"eq.{entry_id}"})
            return
        self._vault_ref.collection("entries").document(entry_id).delete()

    def list_raw_entries(self) -> List[Dict[str, Any]]:
        """Return all stored entry documents/rows (encrypted fields remain ciphertext)."""
        self._require_setup()
        if self._backend == "supabase":
            resp = self._sb_request(
                "GET",
                "vault_entries",
                params={"user_key": f"eq.{self._USER_KEY}", "select": "*"},
            )
            return list(resp.json())
        docs = self._vault_ref.collection("entries").get()
        return [d.to_dict() for d in docs]

    # ── Guards ───────────────────────────────────────────────────────────

    def _require_backend(self) -> None:
        if self._backend is None:
            raise VaultFirebaseError(
                "Vault backend is not configured. "
                "Set SUPABASE_URL and SUPABASE_KEY/SUPABASE_SECRET_KEY in .env."
            )
        if self._backend == "supabase" and (self._supabase_schema_missing or self._supabase_auth_error):
            # Re-check once in case the user just ran the schema SQL
            self._load_vault_meta()
            if self._supabase_auth_error:
                raise VaultFirebaseError(
                    "Supabase authorization failed. Add SUPABASE_SECRET_KEY (sb_secret_...) "
                    "to .env or enable access policies in Supabase."
                )
            if self._supabase_schema_missing:
                raise VaultFirebaseError(
                    "Supabase tables 'vault_meta' / 'vault_entries' do not exist yet. "
                    "Run vault/supabase_schema.sql in your Supabase SQL Editor."
                )

    def _require_setup(self) -> None:
        self._require_backend()
        if not self._is_setup:
            self._load_vault_meta()
        if not self._is_setup:
            raise VaultNotSetupError(
                "Vault has not been set up yet. "
                "Ask the user to run vault_setup with a 16-character PIN."
            )

    def _require_unlocked(self) -> None:
        self._require_setup()
        if self._is_locked or self._pin_key is None:
            raise VaultLockedError(
                "Vault is locked. "
                "Please ask the user for their 16-character PIN to unlock the vault."
            )

    # ── Setup ────────────────────────────────────────────────────────────

    def setup_vault(self, pin: str) -> Dict[str, Any]:
        """
        First-time vault creation. Generates salt, hashes PIN, stores in cloud DB.
        Auto-unlocks for the setup session.
        """
        self._require_backend()

        if self._is_setup:
            return {
                "success": False,
                "error": "Vault is already set up. Use vault_unlock to access it.",
            }

        valid, msg = validate_pin_format(pin)
        if not valid:
            return {"success": False, "error": msg}

        try:
            salt = generate_salt()
            pin_hash = hash_pin_for_verification(pin, salt)

            self._save_meta_record({
                "salt_b64": base64.b64encode(salt).decode("utf-8"),
                "pin_hash": pin_hash,
                "created_at": _utcnow(),
                "vault_version": "1.0",
            })

            self._salt = salt
            self._pin_hash = pin_hash
            self._is_setup = True

            self._pin_key = derive_pin_key(pin, salt)
            self._is_locked = False

            logger.info("Vault: Setup complete (%s).", self._backend)
            return {
                "success": True,
                "message": (
                    "Vault created and secured with your PIN. "
                    "Auto-unlocked for this setup session."
                ),
            }
        except Exception as exc:
            logger.error("Vault setup error: %s", exc)
            return {"success": False, "error": str(exc)}

    # ── Lock / Unlock ────────────────────────────────────────────────────

    def unlock(self, pin: str) -> Dict[str, Any]:
        """Verify PIN, derive master key."""
        self._require_setup()

        valid, msg = validate_pin_format(pin)
        if not valid:
            return {"success": False, "error": msg}

        if not verify_pin(pin, self._salt, self._pin_hash):
            return {"success": False, "error": "Incorrect PIN. Vault remains locked."}

        self._pin_key = derive_pin_key(pin, self._salt)
        self._is_locked = False
        logger.info("Vault: Unlocked.")
        return {"success": True, "message": "Vault unlocked."}

    def lock(self) -> Dict[str, Any]:
        """Wipe PIN key from memory immediately."""
        self._pin_key = None
        self._is_locked = True
        logger.info("Vault: Locked — PIN key cleared from memory.")
        return {"success": True, "message": "Vault locked."}

    @property
    def is_locked(self) -> bool:
        return self._is_locked

    def status(self) -> Dict[str, Any]:
        if self._backend is None:
            return {
                "status": "vault_not_configured",
                "locked": True,
                "setup": False,
                "entry_count": 0,
                "message": (
                    "Vault database is not configured. "
                    "Set SUPABASE_URL and SUPABASE_KEY in .env to enable the vault."
                ),
            }

        if self._backend == "supabase" and (self._supabase_schema_missing or self._supabase_auth_error):
            self._load_vault_meta()

        if self._backend == "supabase" and self._supabase_auth_error:
            return {
                "status": "supabase_auth_error",
                "backend": "supabase",
                "locked": True,
                "setup": False,
                "entry_count": 0,
                "message": (
                    "Supabase rejected access. Add SUPABASE_SECRET_KEY (sb_secret_...) "
                    "to .env or configure RLS policies."
                ),
            }

        if self._backend == "supabase" and self._supabase_schema_missing:
            return {
                "status": "supabase_schema_missing",
                "backend": "supabase",
                "locked": True,
                "setup": False,
                "entry_count": 0,
                "message": (
                    "Supabase connected, but tables 'vault_meta' and 'vault_entries' are missing. "
                    "Run vault/supabase_schema.sql in your Supabase SQL Editor."
                ),
            }

        count = 0
        try:
            if self._is_setup:
                count = len(self.list_raw_entries())
        except Exception:
            pass
        return {
            "status": "locked" if self._is_locked else "unlocked",
            "backend": self._backend,
            "locked": self._is_locked,
            "setup": self._is_setup,
            "entry_count": count,
        }

    # ── Entry CRUD ───────────────────────────────────────────────────────

    def add_entry(
        self,
        *,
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
        try:
            self._require_setup()

            needs_unlock = bool(password or phone_number)
            if needs_unlock:
                self._require_unlocked()

            entry_id = str(uuid.uuid4())
            now = _utcnow()

            entry: Dict[str, Any] = {
                "id": entry_id,
                "name": name,
                "category": category.lower().strip(),
                "platform": platform.lower().strip(),
                "email": email,
                "username": username,
                "recovery_email": recovery_email,
                "has_2fa": bool(has_2fa),
                "has_recovery_email": bool(recovery_email),
                "has_backup_codes": False,
                "has_phone": bool(phone_number),
                "has_gmail_api": False,
                "notes": notes,
                "security_score": 0,
                "created_at": now,
                "updated_at": now,
                "password_enc": encrypt(password, self._pin_key) if password else "",
                "phone_enc": encrypt(phone_number, self._pin_key) if phone_number else "",
                "backup_codes_enc": "",
                "gmail_api_key_enc": "",
            }

            from vault.security_auditor import SecurityAuditor
            score, issues = SecurityAuditor.audit_entry(entry)
            entry["security_score"] = score

            self._insert_entry_record(entry)

            logger.info("Vault: Entry added — %s / %s", name, platform)
            return {
                "success": True,
                "entry_id": entry_id,
                "name": name,
                "security_score": score,
                "security_issues": issues,
                "note": "Password and phone are encrypted. Email is always visible.",
            }
        except Exception as exc:
            logger.error("Vault add_entry error: %s", exc)
            return {"success": False, "error": str(exc)}

    def get_entry(self, query: str) -> Dict[str, Any]:
        try:
            docs = self.list_raw_entries()
            q = query.lower()
            match: Optional[Dict[str, Any]] = None

            for d in docs:
                doc_id = str(d.get("id", "")).lower()
                if (
                    q == doc_id
                    or q in str(d.get("name", "")).lower()
                    or q in str(d.get("platform", "")).lower()
                    or q in str(d.get("email", "")).lower()
                ):
                    match = d
                    break

            if not match:
                return {"success": False, "error": f"No vault entry found matching '{query}'."}

            result: Dict[str, Any] = {
                "success": True,
                "id": match.get("id"),
                "name": match.get("name"),
                "category": match.get("category"),
                "platform": match.get("platform"),
                "email": match.get("email"),
                "username": match.get("username"),
                "recovery_email": match.get("recovery_email"),
                "has_2fa": match.get("has_2fa"),
                "notes": match.get("notes"),
                "security_score": match.get("security_score"),
                "has_gmail_api": match.get("has_gmail_api", False),
            }

            if not self._is_locked and self._pin_key is not None:
                result["password"] = (
                    decrypt(match["password_enc"], self._pin_key)
                    if match.get("password_enc")
                    else "(not set)"
                )
                result["phone_number"] = (
                    decrypt(match["phone_enc"], self._pin_key)
                    if match.get("phone_enc")
                    else "(not set)"
                )
                if match.get("backup_codes_enc"):
                    result["backup_codes"] = json.loads(
                        decrypt(match["backup_codes_enc"], self._pin_key)
                    )
            else:
                result["password"] = "🔒 Vault locked — enter PIN to reveal"
                result["phone_number"] = "🔒 Vault locked — enter PIN to reveal"

            return result
        except Exception as exc:
            logger.error("Vault get_entry error: %s", exc)
            return {"success": False, "error": str(exc)}

    def list_entries(self, category: Optional[str] = None) -> Dict[str, Any]:
        try:
            docs = self.list_raw_entries()
            entries = []

            for d in docs:
                if category and str(d.get("category", "")).lower() != category.lower():
                    continue
                entries.append({
                    "id": d.get("id"),
                    "name": d.get("name"),
                    "category": d.get("category"),
                    "platform": d.get("platform"),
                    "email": d.get("email"),
                    "username": d.get("username"),
                    "has_2fa": d.get("has_2fa"),
                    "has_recovery_email": d.get("has_recovery_email"),
                    "has_backup_codes": d.get("has_backup_codes"),
                    "has_phone": d.get("has_phone"),
                    "has_gmail_api": d.get("has_gmail_api", False),
                    "security_score": d.get("security_score"),
                })

            return {
                "success": True,
                "count": len(entries),
                "entries": entries,
                "note": "Email addresses shown in plain. Passwords require PIN unlock.",
            }
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def update_entry(self, entry_id: str, field: str, new_value: str) -> Dict[str, Any]:
        try:
            self._require_setup()
            existing = self._get_entry_record(entry_id)
            if not existing:
                return {"success": False, "error": f"Entry {entry_id} not found."}

            if field in _PIN_FIELDS:
                self._require_unlocked()
                enc_field = _PIN_FIELDS[field]
                updates: Dict[str, Any] = {
                    enc_field: encrypt(new_value, self._pin_key),
                    "updated_at": _utcnow(),
                }
                if field == "phone_number":
                    updates["has_phone"] = True
                self._update_entry_record(entry_id, updates)

            elif field == "backup_codes":
                self._require_unlocked()
                codes = json.loads(new_value) if isinstance(new_value, str) else new_value
                self._update_entry_record(entry_id, {
                    "backup_codes_enc": encrypt(json.dumps(codes), self._pin_key),
                    "has_backup_codes": True,
                    "updated_at": _utcnow(),
                })

            elif field in _PLAIN_FIELDS:
                val: Any = new_value
                if field == "has_2fa":
                    val = str(new_value).lower() in ("true", "1", "yes", "y")
                updates = {field: val, "updated_at": _utcnow()}
                if field == "recovery_email":
                    updates["has_recovery_email"] = bool(new_value)
                self._update_entry_record(entry_id, updates)

            else:
                return {
                    "success": False,
                    "error": (
                        f"Unknown or non-updatable field: '{field}'. "
                        "Valid fields: name, email, username, password, phone_number, "
                        "recovery_email, has_2fa, notes, backup_codes."
                    ),
                }

            data = self._get_entry_record(entry_id) or {}
            from vault.security_auditor import SecurityAuditor
            score, _ = SecurityAuditor.audit_entry(data)
            self._update_entry_record(entry_id, {"security_score": score})

            return {
                "success": True,
                "message": f"Field '{field}' updated. Security score: {score}/100.",
            }
        except VaultLockedError:
            return {
                "success": False,
                "error": "Vault is locked. Enter PIN to update sensitive fields.",
            }
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def delete_entry(self, entry_id: str) -> Dict[str, Any]:
        try:
            self._require_setup()
            self._delete_entry_record(entry_id)
            logger.info("Vault: Entry %s deleted.", entry_id)
            return {"success": True, "message": f"Entry {entry_id} permanently deleted."}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    # ── Backup codes ─────────────────────────────────────────────────────

    def add_backup_codes(self, entry_id: str, codes: List[str]) -> Dict[str, Any]:
        try:
            self._require_unlocked()
            if not self._get_entry_record(entry_id):
                return {"success": False, "error": "Entry not found."}

            self._update_entry_record(entry_id, {
                "backup_codes_enc": encrypt(json.dumps(codes), self._pin_key),
                "has_backup_codes": True,
                "updated_at": _utcnow(),
            })

            data = self._get_entry_record(entry_id) or {}
            from vault.security_auditor import SecurityAuditor
            score, _ = SecurityAuditor.audit_entry(data)
            self._update_entry_record(entry_id, {"security_score": score})

            return {
                "success": True,
                "message": f"{len(codes)} backup codes stored and encrypted. Score updated.",
            }
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def get_backup_codes(self, entry_id: str) -> Dict[str, Any]:
        try:
            self._require_unlocked()
            data = self._get_entry_record(entry_id)
            if not data:
                return {"success": False, "error": "Entry not found."}
            if not data.get("backup_codes_enc"):
                return {"success": True, "codes": [], "message": "No backup codes stored."}
            codes = json.loads(decrypt(data["backup_codes_enc"], self._pin_key))
            return {"success": True, "codes": codes, "count": len(codes)}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    # ── Gmail API key (machine key — no PIN) ─────────────────────────────

    def store_gmail_api_key(self, entry_id: str, api_key: str) -> Dict[str, Any]:
        try:
            self._require_setup()
            if not self._get_entry_record(entry_id):
                return {"success": False, "error": "Entry not found."}

            self._update_entry_record(entry_id, {
                "gmail_api_key_enc": encrypt(api_key, self._machine_key),
                "has_gmail_api": True,
                "updated_at": _utcnow(),
            })
            return {
                "success": True,
                "message": (
                    "Gmail API key stored. "
                    "Agent can now manage this inbox automatically without asking for your PIN."
                ),
            }
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def get_gmail_api_key(self, entry_id: str) -> Dict[str, Any]:
        try:
            self._require_setup()
            data = self._get_entry_record(entry_id)
            if not data:
                return {"success": False, "error": "Entry not found."}
            if not data.get("gmail_api_key_enc"):
                return {
                    "success": False,
                    "error": (
                        f"No Gmail API key stored for this account ({data.get('email', '')}). "
                        "Ask the user to provide their Gmail API key."
                    ),
                }
            api_key = decrypt(data["gmail_api_key_enc"], self._machine_key)
            return {
                "success": True,
                "api_key": api_key,
                "email": data.get("email", ""),
                "entry_id": entry_id,
            }
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    # ── Export ───────────────────────────────────────────────────────────

    def export_encrypted_backup(self, file_path: str) -> Dict[str, Any]:
        try:
            entries = self.list_raw_entries()

            backup = {
                "exported_at": _utcnow(),
                "vault_version": "1.0",
                "entry_count": len(entries),
                "note": (
                    "All sensitive fields (password_enc, phone_enc, backup_codes_enc, "
                    "gmail_api_key_enc) are AES-256-GCM encrypted. "
                    "This file cannot be read without the original PIN and machine key."
                ),
                "entries": entries,
            }

            with open(file_path, "w", encoding="utf-8") as fh:
                json.dump(backup, fh, indent=2, ensure_ascii=False)

            logger.info("Vault: Exported %d entries to %s", len(entries), file_path)
            return {
                "success": True,
                "file": file_path,
                "entries_exported": len(entries),
                "message": (
                    f"Vault backup saved to {file_path}. "
                    "All sensitive data remains encrypted — safe to store."
                ),
            }
        except Exception as exc:
            return {"success": False, "error": str(exc)}
