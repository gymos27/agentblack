"""
AgentBlack Vnext — Gemini / Gemma LLM Client (google-genai SDK)
Supports per-call system prompts, function calls, conversation history,
embedding, and token estimation without grpc/cygrpc dependencies.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from google import genai
from google.genai import types

from llm.key_manager import get_key_manager

logger = logging.getLogger("agent_black.llm.gemini")


@dataclass(frozen=True)
class GeminiResult:
    text: str
    function_calls: List[Dict[str, Any]]
    raw: Any
    latency_s: float


class GeminiClient:
    """
    Wrapper around google-genai that:
    - supports per-call system prompts
    - parses function calls
    - maintains compatibility with UCM-managed context & history
    - preserves full conversation history across API key rotations and model fallbacks
    - provides token estimation and embeddings
    """

    def __init__(
        self,
        *,
        api_key: str,
        api_keys: Optional[List[str]] = None,
        model_name: str,
        fallback_model_name: Optional[str] = None,
        generation_config: Dict[str, Any],
        request_timeout_s: int = 30,
        deadline_retries: int = 0,
    ) -> None:
        self._model_name = model_name
        self._primary_model_name = model_name
        self._fallback_model_name = fallback_model_name
        self._on_fallback = False
        self._generation_config = generation_config
        self._request_timeout_s = max(5, int(request_timeout_s))
        self._deadline_retries = max(0, int(deadline_retries))

        # Kept for backward compatibility with session registry callers
        self._chat_sessions: Dict[str, Any] = {}
        self._history_registry: Dict[str, List[Any]] = {}

        self._km = get_key_manager()

        active_key = self._km.get_active_key(self._model_name)
        self._current_configured_key = active_key
        self._client = self._build_client(active_key)

    def _build_client(self, api_key: str) -> genai.Client:
        return genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=self._request_timeout_s * 1000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    def _convert_tools(self, tools: Optional[List[Any]]) -> Optional[List[types.Tool]]:
        if not tools:
            return None
        converted: List[types.Tool] = []
        for item in tools:
            if isinstance(item, types.Tool):
                converted.append(item)
            elif isinstance(item, dict) and item.get("function_declarations"):
                converted.append(
                    types.Tool(function_declarations=item["function_declarations"])
                )
        return converted or None

    def _build_config(
        self,
        *,
        system_prompt: str,
        tools: Optional[List[Any]] = None,
    ) -> types.GenerateContentConfig:
        cfg_kwargs: Dict[str, Any] = {}
        if system_prompt:
            cfg_kwargs["system_instruction"] = system_prompt
        if "temperature" in self._generation_config:
            cfg_kwargs["temperature"] = self._generation_config["temperature"]
        if "max_output_tokens" in self._generation_config:
            cfg_kwargs["max_output_tokens"] = self._generation_config["max_output_tokens"]
        if "top_p" in self._generation_config:
            cfg_kwargs["top_p"] = self._generation_config["top_p"]
        converted_tools = self._convert_tools(tools)
        if converted_tools:
            cfg_kwargs["tools"] = converted_tools
        return types.GenerateContentConfig(**cfg_kwargs)

    # ── Model fallback ──────────────────────────────────────────────────

    def _switch_to_fallback(self, on_event: Optional[callable] = None) -> bool:
        """
        Switch the brain to the fallback model when the primary model fails
        or all keys are exhausted for the primary model.
        """
        if self._on_fallback or not self._fallback_model_name:
            return False

        self._on_fallback = True
        self._model_name = self._fallback_model_name

        new_key = self._km.get_active_key(self._model_name)
        if on_event and new_key != self._current_configured_key:
            old_key_display = f"...{self._current_configured_key[-4:]}" if self._current_configured_key else ""
            new_key_display = f"...{new_key[-4:]}" if new_key else ""
            on_event("api_key_changing", {
                "old_key": old_key_display,
                "next_key": new_key_display,
                "model": self._model_name,
            })

        self._client = self._build_client(new_key)
        if on_event and new_key != self._current_configured_key:
            on_event("api_key_changed", {
                "new_key": f"...{new_key[-4:]}" if new_key else "",
                "model": self._model_name,
            })
        self._current_configured_key = new_key
        self._chat_sessions.clear()

        logger.warning(
            "[GeminiClient] Brain model fallback activated: %s -> %s",
            self._primary_model_name,
            self._fallback_model_name,
        )
        return True

    # ── Single-turn generation ──────────────────────────────────────────

    @staticmethod
    def _describe_api_error(
        error: Exception,
        *,
        model: str,
        attempt: int,
        elapsed_s: float,
    ) -> Dict[str, Any]:
        error_type = f"{error.__class__.__module__}.{error.__class__.__name__}"
        code = getattr(error, "code", None)
        if callable(code):
            try:
                code = code()
            except Exception:
                code = None
        if hasattr(code, "value"):
            code = code.value
        status_code = getattr(error, "status_code", None) or code
        details = {
            "provider": "Google Gemini",
            "model": model,
            "attempt": attempt,
            "elapsed_seconds": round(elapsed_s, 3),
            "exception_type": error_type,
            "status_code": str(status_code) if status_code is not None else None,
            "api_message": str(error),
            "exact_error": f"{error_type}: {error}",
        }
        try:
            setattr(error, "agentblack_api_error", details)
        except Exception:
            pass
        return details

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tools: Optional[List[Dict[str, Any]]] = None,
        on_event: Optional[callable] = None,
    ) -> GeminiResult:
        """Single-turn generation via google-genai."""
        start = time.time()
        gen_config = self._build_config(system_prompt=system_prompt, tools=tools)

        max_attempts = 3
        deadline_attempts = 0
        request_attempt = 0

        resp = None
        for attempt in range(max_attempts):
            try:
                request_attempt += 1
                if on_event:
                    on_event("llm_request_started", {
                        "attempt": request_attempt,
                        "timeout_seconds": self._request_timeout_s,
                        "model": self._model_name,
                    })
                resp = self._client.models.generate_content(
                    model=self._model_name,
                    contents=user_prompt,
                    config=gen_config,
                )
                break
            except Exception as e:
                err_str = str(e).lower()
                is_disconnect = (
                    "server disconnected" in err_str
                    or "remoteprotocol" in err_str
                    or "remoteprot" in err_str
                    or "without sending a response" in err_str
                    or "connection reset" in err_str
                    or "peer closed connection" in err_str
                )
                is_overload = is_disconnect or ("503" in str(e) and any(
                    kw in err_str
                    for kw in [
                        "unavailable",
                        "overloaded",
                        "high demand",
                        "temporarily",
                        "service_unavailable",
                        "server error",
                    ]
                ))
                is_quota = "429" in err_str or "quota" in err_str or "exhausted" in err_str or "resource_exhausted" in err_str
                is_deadline = "deadline exceeded" in err_str or "504" in err_str or "timed out" in err_str or "timeout" in err_str
                is_not_found = "404" in str(e) or "not_found" in err_str
                error_payload = self._describe_api_error(
                    e,
                    model=self._model_name,
                    attempt=request_attempt,
                    elapsed_s=time.time() - start,
                )

                if is_not_found and not self._on_fallback:
                    previous_model = self._model_name
                    if self._switch_to_fallback(on_event=on_event):
                        if on_event:
                            on_event("llm_request_error", {**error_payload, "will_retry": True})
                            on_event("llm_model_failover", {
                                "from_model": previous_model,
                                "to_model": self._model_name,
                                "reason": error_payload["exact_error"],
                            })
                        return self.generate(
                            system_prompt=system_prompt,
                            user_prompt=user_prompt,
                            tools=tools,
                            on_event=on_event,
                        )

                if is_quota or is_overload:
                    error_type = "429" if is_quota else "503"

                    if attempt < max_attempts - 1:
                        if on_event:
                            on_event("llm_request_error", {**error_payload, "will_retry": True})
                        sleep_time = 4 * (attempt + 1)
                        if on_event:
                            on_event("rate_limit_retry", {
                                "error": error_type,
                                "seconds": sleep_time,
                                "attempt": attempt + 1,
                                "max_attempts": max_attempts - 1,
                            })
                        time.sleep(sleep_time)
                        continue

                    if is_quota:
                        next_key = self._km.get_next_key(self._current_configured_key, self._model_name)
                        if next_key != self._current_configured_key:
                            if on_event:
                                on_event("llm_request_error", {**error_payload, "will_retry": True})
                                on_event("api_key_changing", {
                                    "old_key": f"...{self._current_configured_key[-4:]}",
                                    "next_key": f"...{next_key[-4:]}",
                                    "model": self._model_name,
                                })
                            self._client = self._build_client(next_key)
                            self._current_configured_key = next_key
                            if on_event:
                                on_event("api_key_changed", {
                                    "new_key": f"...{next_key[-4:]}",
                                    "model": self._model_name,
                                })
                            return self.generate(
                                system_prompt=system_prompt,
                                user_prompt=user_prompt,
                                tools=tools,
                                on_event=on_event,
                            )

                    if not self._on_fallback and self._fallback_model_name:
                        previous_model = self._model_name
                        if self._switch_to_fallback(on_event=on_event):
                            if on_event:
                                on_event("llm_request_error", {**error_payload, "will_retry": True})
                                on_event("llm_model_failover", {
                                    "from_model": previous_model,
                                    "to_model": self._model_name,
                                    "reason": error_payload["exact_error"],
                                })
                            return self.generate(
                                system_prompt=system_prompt,
                                user_prompt=user_prompt,
                                tools=tools,
                                on_event=on_event,
                            )

                    if on_event:
                        on_event("llm_request_error", {**error_payload, "will_retry": False})
                    raise e

                elif is_deadline:
                    if not self._on_fallback:
                        if on_event:
                            on_event("llm_request_error", {**error_payload, "will_retry": True})
                        previous_model = self._model_name
                        if self._switch_to_fallback(on_event=on_event):
                            if on_event:
                                on_event("llm_model_failover", {
                                    "from_model": previous_model,
                                    "to_model": self._model_name,
                                    "reason": error_payload["exact_error"],
                                })
                            return self.generate(
                                system_prompt=system_prompt,
                                user_prompt=user_prompt,
                                tools=tools,
                                on_event=on_event,
                            )
                    if deadline_attempts < self._deadline_retries:
                        deadline_attempts += 1
                        if on_event:
                            on_event("llm_request_error", {**error_payload, "will_retry": True})
                            on_event("llm_deadline_retry", {
                                "attempt": deadline_attempts,
                                "max_attempts": self._deadline_retries,
                                "timeout_seconds": self._request_timeout_s,
                                "model": self._model_name,
                            })
                        continue
                    if on_event:
                        on_event("llm_request_error", {**error_payload, "will_retry": False})
                    raise e
                else:
                    if on_event:
                        on_event("llm_request_error", {**error_payload, "will_retry": False})
                    raise e

        calls = self._extract_function_calls(resp)
        text = self._extract_text(resp) if not calls else ""
        return GeminiResult(
            text=text,
            function_calls=calls,
            raw=resp,
            latency_s=time.time() - start,
        )

    # ── Multi-turn generation (with history) ────────────────────────────

    def generate_with_history(
        self,
        *,
        session_id: str,
        system_prompt: str,
        user_prompt: str,
        tools: Optional[List[Dict[str, Any]]] = None,
        on_event: Optional[callable] = None,
    ) -> GeminiResult:
        """
        Multi-turn generation with UCM-managed context injected in user_prompt.
        """
        return self.generate(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            tools=tools,
            on_event=on_event,
        )

    # ── Session management ──────────────────────────────────────────────

    def clear_session(self, session_id: str) -> None:
        if session_id == "*":
            self._chat_sessions.clear()
            self._history_registry.clear()
        else:
            self._chat_sessions.pop(session_id, None)
            self._history_registry.pop(session_id, None)

    # ── Token estimation ────────────────────────────────────────────────

    def count_tokens(self, text: str) -> int:
        if not text:
            return 0
        return max(1, len(text) // 4)

    # ── Internal helpers ────────────────────────────────────────────────

    @staticmethod
    def _clean_value(obj: Any) -> Any:
        if isinstance(obj, (str, bytes, int, float, bool)) or obj is None:
            return obj
        if hasattr(obj, "items"):
            return {k: GeminiClient._clean_value(v) for k, v in obj.items()}
        try:
            return [GeminiClient._clean_value(x) for x in obj]
        except TypeError:
            return obj

    def _extract_function_calls(self, response: Any) -> List[Dict[str, Any]]:
        calls: List[Dict[str, Any]] = []
        try:
            candidates = getattr(response, "candidates", None) or []
            if not candidates:
                return calls
            content = getattr(candidates[0], "content", None)
            parts = getattr(content, "parts", None) or []
            for part in parts:
                fc = getattr(part, "function_call", None)
                if not fc:
                    continue
                args_obj = getattr(fc, "args", None)
                try:
                    args = dict(args_obj) if args_obj is not None else {}
                except Exception:
                    try:
                        args = json.loads(str(args_obj))
                    except Exception:
                        args = {"_raw": str(args_obj)}
                calls.append({"name": fc.name, "args": self._clean_value(args)})
        except Exception as e:
            logger.warning("Failed parsing function calls: %s", e)
        return calls

    @staticmethod
    def _extract_text(response: Any) -> str:
        try:
            candidates = getattr(response, "candidates", None) or []
            if not candidates:
                return ""
            content = getattr(candidates[0], "content", None)
            parts = getattr(content, "parts", None) or []
            text_parts = [
                part.text
                for part in parts
                if getattr(part, "text", None) and not getattr(part, "thought", False)
            ]
            return "".join(text_parts).strip()
        except Exception:
            return ""

    def embed_text(self, text: str, *, model: str = "models/gemini-embedding-001") -> List[float]:
        """
        Returns embedding vector for semantic/vector memory retrieval.
        """
        if not text:
            return []
        key = self._km.get_active_key(model)
        client = self._client if key == self._current_configured_key else self._build_client(key)
        resp = client.models.embed_content(model=model, contents=text)
        embeddings = getattr(resp, "embeddings", None) or []
        if not embeddings:
            return []
        values = getattr(embeddings[0], "values", None)
        return list(values) if values else []
