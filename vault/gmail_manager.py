"""
AgentBlack Vault — Gmail Manager
==================================
Manages Gmail accounts using API keys stored in the vault.
API keys are encrypted with the machine key — no PIN needed per call.
The agent can manage Gmail automatically without asking the user for PIN.

Supported operations:
  - get_summary       List unread emails
  - search_emails     Query emails with Gmail search syntax
  - read_email        Read full email body
  - send_reply        Reply in a thread
  - send_email        Send a new email
  - mark_as_read      Mark email(s) as read
  - list_labels       List Gmail labels/folders

OAuth2 setup (recommended):
  The API key stored in vault should be a JSON string of OAuth2 credentials:
  {
    "token": "...",
    "refresh_token": "...",
    "token_uri": "https://oauth2.googleapis.com/token",
    "client_id": "...",
    "client_secret": "...",
    "scopes": ["https://www.googleapis.com/auth/gmail.modify"]
  }
"""

from __future__ import annotations

import base64
import json
import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, Dict, List, Optional

logger = logging.getLogger("agent_black.vault.gmail")


class GmailManager:
    """Gmail inbox management via Gmail API v1."""

    def __init__(self, vault_manager) -> None:
        self._vm = vault_manager
        self._services: Dict[str, Any] = {}   # entry_id → cached service

    # ── Service builder ─────────────────────────────────────────────────

    def _get_service(self, entry_id: str):
        """Build (or return cached) authenticated Gmail API service."""
        if entry_id in self._services:
            return self._services[entry_id]

        try:
            from googleapiclient.discovery import build  # type: ignore
            from google.oauth2.credentials import Credentials  # type: ignore

            key_result = self._vm.get_gmail_api_key(entry_id)
            if not key_result.get("success"):
                raise ValueError(key_result.get("error", "No Gmail API key found."))

            raw = key_result["api_key"]

            # Try JSON OAuth2 credentials first
            try:
                creds_dict = json.loads(raw)
                creds = Credentials(
                    token=creds_dict.get("token"),
                    refresh_token=creds_dict.get("refresh_token"),
                    token_uri=creds_dict.get(
                        "token_uri", "https://oauth2.googleapis.com/token"
                    ),
                    client_id=creds_dict.get("client_id"),
                    client_secret=creds_dict.get("client_secret"),
                    scopes=creds_dict.get(
                        "scopes", ["https://www.googleapis.com/auth/gmail.modify"]
                    ),
                )
                service = build("gmail", "v1", credentials=creds)
            except (json.JSONDecodeError, KeyError):
                # Fallback: treat as API key string
                service = build("gmail", "v1", developerKey=raw)

            self._services[entry_id] = service
            return service

        except ImportError:
            raise RuntimeError(
                "Google API client not installed. "
                "Run: pip install google-api-python-client google-auth-httplib2 google-auth-oauthlib"
            )

    def _headers_dict(self, payload: Dict) -> Dict[str, str]:
        """Extract email headers as a flat dict."""
        return {
            h["name"]: h["value"]
            for h in payload.get("headers", [])
        }

    def _decode_body(self, payload: Dict) -> str:
        """Extract and decode the text/plain body from a Gmail message payload."""
        body = ""
        if "parts" in payload:
            for part in payload["parts"]:
                if part.get("mimeType") == "text/plain":
                    data = part.get("body", {}).get("data", "")
                    if data:
                        body = base64.urlsafe_b64decode(data + "==").decode(
                            "utf-8", errors="replace"
                        )
                        break
        elif payload.get("body", {}).get("data"):
            body = base64.urlsafe_b64decode(
                payload["body"]["data"] + "=="
            ).decode("utf-8", errors="replace")
        return body

    # ── Public methods ───────────────────────────────────────────────────

    def get_summary(
        self, entry_id: str, max_results: int = 10, label: str = "INBOX"
    ) -> Dict[str, Any]:
        """
        List recent unread emails for a Gmail account.
        Returns sender, subject, date, snippet — no full body.
        """
        try:
            service = self._get_service(entry_id)
            response = (
                service.users()
                .messages()
                .list(
                    userId="me",
                    labelIds=[label, "UNREAD"],
                    maxResults=max_results,
                )
                .execute()
            )

            messages = response.get("messages", [])
            summaries = []

            for meta in messages:
                msg = (
                    service.users()
                    .messages()
                    .get(
                        userId="me",
                        id=meta["id"],
                        format="metadata",
                        metadataHeaders=["From", "Subject", "Date"],
                    )
                    .execute()
                )
                hdrs = self._headers_dict(msg.get("payload", {}))
                summaries.append({
                    "id": meta["id"],
                    "thread_id": msg.get("threadId"),
                    "from": hdrs.get("From", ""),
                    "subject": hdrs.get("Subject", ""),
                    "date": hdrs.get("Date", ""),
                    "snippet": msg.get("snippet", ""),
                })

            key_info = self._vm.get_gmail_api_key(entry_id)
            return {
                "success": True,
                "account_email": key_info.get("email", ""),
                "unread_count": response.get("resultSizeEstimate", len(summaries)),
                "messages": summaries,
            }
        except Exception as exc:
            logger.error("Gmail get_summary error: %s", exc)
            return {"success": False, "error": str(exc)}

    def search_emails(
        self, entry_id: str, query: str, max_results: int = 10
    ) -> Dict[str, Any]:
        """
        Search emails with Gmail query syntax (e.g., 'from:boss subject:invoice').
        """
        try:
            service = self._get_service(entry_id)
            response = (
                service.users()
                .messages()
                .list(userId="me", q=query, maxResults=max_results)
                .execute()
            )

            messages = response.get("messages", [])
            results = []

            for meta in messages:
                msg = (
                    service.users()
                    .messages()
                    .get(
                        userId="me",
                        id=meta["id"],
                        format="metadata",
                        metadataHeaders=["From", "Subject", "Date"],
                    )
                    .execute()
                )
                hdrs = self._headers_dict(msg.get("payload", {}))
                results.append({
                    "id": meta["id"],
                    "thread_id": msg.get("threadId"),
                    "from": hdrs.get("From", ""),
                    "subject": hdrs.get("Subject", ""),
                    "date": hdrs.get("Date", ""),
                    "snippet": msg.get("snippet", ""),
                })

            return {
                "success": True,
                "query": query,
                "results": results,
                "count": len(results),
            }
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def read_email(self, entry_id: str, message_id: str) -> Dict[str, Any]:
        """Read the full content of a specific email by message ID."""
        try:
            service = self._get_service(entry_id)
            msg = (
                service.users()
                .messages()
                .get(userId="me", id=message_id, format="full")
                .execute()
            )

            payload = msg.get("payload", {})
            hdrs = self._headers_dict(payload)
            body = self._decode_body(payload)

            return {
                "success": True,
                "id": message_id,
                "thread_id": msg.get("threadId"),
                "from": hdrs.get("From", ""),
                "to": hdrs.get("To", ""),
                "subject": hdrs.get("Subject", ""),
                "date": hdrs.get("Date", ""),
                "body": body[:6000],   # cap at 6K chars for context window
                "truncated": len(body) > 6000,
            }
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def send_email(
        self,
        entry_id: str,
        to: str,
        subject: str,
        body: str,
        thread_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Send an email (or reply in a thread if thread_id is provided).
        """
        try:
            service = self._get_service(entry_id)
            message = MIMEMultipart()
            message["to"] = to
            message["subject"] = subject
            message.attach(MIMEText(body, "plain"))
            raw = base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")

            body_payload: Dict[str, Any] = {"raw": raw}
            if thread_id:
                body_payload["threadId"] = thread_id

            result = (
                service.users()
                .messages()
                .send(userId="me", body=body_payload)
                .execute()
            )

            return {
                "success": True,
                "message_id": result.get("id"),
                "thread_id": result.get("threadId"),
                "to": to,
                "subject": subject,
            }
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def mark_as_read(self, entry_id: str, message_id: str) -> Dict[str, Any]:
        """Mark a specific email as read."""
        try:
            service = self._get_service(entry_id)
            service.users().messages().modify(
                userId="me",
                id=message_id,
                body={"removeLabelIds": ["UNREAD"]},
            ).execute()
            return {"success": True, "message": f"Email {message_id} marked as read."}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def list_labels(self, entry_id: str) -> Dict[str, Any]:
        """List all Gmail labels/folders for the account."""
        try:
            service = self._get_service(entry_id)
            result = service.users().labels().list(userId="me").execute()
            labels = [
                {"id": lbl["id"], "name": lbl["name"]}
                for lbl in result.get("labels", [])
            ]
            return {"success": True, "labels": labels, "count": len(labels)}
        except Exception as exc:
            return {"success": False, "error": str(exc)}
