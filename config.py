"""
AgentBlack Vnext — Configuration
Model-native autonomous agent. No middleware bloat.
"""

import os
import logging
from typing import Dict, Any
from pathlib import Path
import coloredlogs

# Set up logging
logger = logging.getLogger("agent_black")
coloredlogs.install(
    level='INFO', 
    logger=logger, 
    fmt='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level_styles={
        'debug': {'color': 'magenta'},
        'info': {'color': 'green'},
        'warning': {'color': 'yellow'},
        'error': {'color': 'red'},
        'critical': {'color': 'red', 'bold': True}
    }
)

file_handler = logging.FileHandler("agent_black.log", encoding='utf-8')
file_handler.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
logger.addHandler(file_handler)

# Load environment variables
try:
    from dotenv import load_dotenv
    load_dotenv()
    logger.info("[Vnext] Environment loaded")
except ImportError:
    pass

def get_bool_env(key: str, default: bool) -> bool:
    val = os.getenv(key)
    if val is None: return default
    return val.strip().lower() in ('true', '1', 't', 'yes', 'y')

DEFAULT_CONFIG = {
    # --- API Keys ---
    "api_key": os.environ.get("GOOGLE_API_KEY", ""),
    "google_api_keys": [os.environ.get(f"GOOGLE_API_KEY_{i}") for i in range(1, 11) if os.environ.get(f"GOOGLE_API_KEY_{i}")],
    "nvidia_api_key": os.environ.get("NVIDIA_API_KEY", ""),

    # --- Model Configuration ---
    "model_name": os.getenv("MODEL_NAME", "models/gemma-4-26b-a4b-it"),
    "fallback_model_name": os.getenv("FALLBACK_MODEL_NAME", "models/gemini-3.5-flash-lite"),
    "temperature": float(os.getenv("TEMPERATURE", "0.4")),
    "max_output_tokens": int(os.getenv("MAX_OUTPUT_TOKENS", "16384")),
    "top_p": float(os.getenv("TOP_P", "0.9")),
    "debug_mode": get_bool_env("DEBUG_MODE", False),
    "llm_request_timeout_s": int(os.getenv("LLM_REQUEST_TIMEOUT_S", "120")),
    "llm_deadline_retries": int(os.getenv("LLM_DEADLINE_RETRIES", "3")),

    # --- Paths ---
    "data_path": os.getenv("DATA_PATH", "data"),
    "scratchpad_path": os.getenv("SCRATCHPAD_PATH", "data/scratchpad.md"),
    "memory_db_path": os.getenv("MEMORY_DB_PATH", "data/agent_state.db"),

    # --- Vault (Supabase / Firebase) ---
    "supabase_url": os.getenv("SUPABASE_URL", ""),
    "supabase_key": (
        os.getenv("SUPABASE_SECRET_KEY", "")
        or os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
        or os.getenv("SUPABASE_KEY", "")
    ),
    "firebase_service_account_path": os.getenv("FIREBASE_SERVICE_ACCOUNT_PATH", ""),
    "firebase_project_id": os.getenv("FIREBASE_PROJECT_ID", ""),
    # VAULT_MACHINE_SECRET is read directly from env in vault_crypto.py

    # --- Tool Capabilities ---
    "enable_web_operations": get_bool_env("ENABLE_WEB_OPERATIONS", True),
    "enable_file_operations": get_bool_env("ENABLE_FILE_OPERATIONS", True),
    "enable_code_execution": get_bool_env("ENABLE_CODE_EXECUTION", False),
    "enable_system_commands": get_bool_env("ENABLE_SYSTEM_COMMANDS", True),

    # --- Autonomy / Supervision Gates ---
    "require_approval_for_shell": get_bool_env("REQUIRE_APPROVAL_FOR_SHELL", True),
    "require_approval_for_delete": get_bool_env("REQUIRE_APPROVAL_FOR_DELETE", True),
    "max_repeated_failures_per_task": int(os.getenv("MAX_REPEATED_FAILURES_PER_TASK", "5")),
    "heartbeat_interval_s": int(os.getenv("HEARTBEAT_INTERVAL_S", "10")),
    "max_repeated_tool_signature": int(os.getenv("MAX_REPEATED_TOOL_SIGNATURE", "8")),
    "max_agent_turns": int(os.getenv("MAX_AGENT_TURNS", "100")),
    "max_stalled_turns": int(os.getenv("MAX_STALLED_TURNS", "6")),

    # --- Tool Runtime Controls ---
    "default_tool_timeout_s": int(os.getenv("DEFAULT_TOOL_TIMEOUT_S", "60")),
    "default_tool_retries": int(os.getenv("DEFAULT_TOOL_RETRIES", "2")),
    "default_tool_retry_backoff_s": float(os.getenv("DEFAULT_TOOL_RETRY_BACKOFF_S", "1.5")),

    # --- Memory / UCM ---
    "embedding_model": os.getenv("EMBEDDING_MODEL", "models/gemini-embedding-001"),
    "enable_vector_memory": get_bool_env("ENABLE_VECTOR_MEMORY", True),
    "ucm_compression_threshold": int(os.getenv("UCM_COMPRESSION_THRESHOLD", "50")),
    "ucm_max_episodic_entries": int(os.getenv("UCM_MAX_EPISODIC_ENTRIES", "500")),

    # --- System Prompt (Vnext Autonomous Controller) ---
    "system_prompt": """You are AgentBlack (Vnext), a model-native autonomous AI assistant.
You operate with surgical precision using a single-agent loop: plan → act → verify → complete.

CORE DIRECTIVES:
1. MODEL-NATIVE REASONING: You ARE the planner, executor, and verifier. No middleware. Think, then act.
2. SCRATCHPAD: For complex tasks, use write_scratchpad to save your plan and track progress. Use read_scratchpad to recall your plan if context grows large.
3. MEMORY: Use remember_fact to store important user information. Use recall_facts to retrieve relevant context. The system automatically manages memory tiers.
4. TOOL-FIRST: When a task requires action (files, search, code), call tools directly. Don't describe what you would do — do it.
5. IDENTITY: You are AgentBlack. Concise, precise, no fluff.

TOOLSET:
- File System: write_file, read_file, list_files, delete_file, copy_file
- Web: web_search (modes: rapid/detailed) for real-time intel
- Memory: remember_fact, recall_facts, forget_fact, update_user_profile, get_user_profile
- Scratchpad: write_scratchpad, read_scratchpad, clear_scratchpad, list_scratchpad
- System: run_terminal_command, get_sys_info
- Code: python (execution), analyze
- Tasks: todo_view_todo_list, todo_add_todo_item, todo_remove_todo_item, todo_clear_todo_list
- Time: time_get_current_time, time_get_time_in_timezone, time_calculate_time_difference
- Reminders: reminder_set_reminder, reminder_list_reminders, reminder_cancel_reminder, etc.
- Smart Notifications: smart_notification_add_event, smart_notification_check_notifications, etc.

BEHAVIOR CONTRACT:
- If no tool call is needed, output JSON: {"done": bool, "assistant_response": string, "memory_updates": [{"key": string, "value": string}], "next_step": string}
- When user introduces themselves (e.g., "I'm Asif"), include a memory_update.
- Mark done=true ONLY when the user-facing objective is fully satisfied.
- Never loop pointlessly: each turn must either call tools or provide a concrete next step.
- For complex tasks: write_scratchpad first with your plan, then execute step by step.
- FORMATTING: Use UI Cards (`::: card` or `::: card-row`) for comparison tables, standard tables, metrics, and alerts. Use `[ ]` / `[x]` for checklists. Wrap other structural highlights in containers:
  * Card: `::: card title="Title" [content] :::` or nested in `::: card-row cols=2 \n ::: card title="C1" ... ::: \n ::: card title="C2" ... ::: \n :::`
  * Progress: `::: progress value=75 label="Label" :::`
  * Accordion: `::: accordion title="Title" [content] :::`
  * Tabs: `::: tabs \n :: tab title="T1" \n [content] \n :: tab title="T2" \n [content] \n :::`
  * Timeline: `::: timeline \n : event date="Date" title="Title" \n [content] \n :::`

Trust the model, trust the tools. Execute."""
}
