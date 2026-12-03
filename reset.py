#!/usr/bin/env python3
"""
AgentBlack Vnext — Reset Script
Wipes the environment to a clean state.

This script cleans up:
1. All __pycache__ directories
2. The runs/ directory (All SQLite databases and session history)
3. data/scratchpad.md (Persistent notes)
4. agent_black.log (Execution logs)
5. Legacy data files (reminders, todo, etc.)
"""

import os
import shutil
import glob
import logging
from pathlib import Path

# Setup simple logging for the reset script itself
logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
logger = logging.getLogger("reset")

def clear_pycache():
    """Remove all __pycache__ directories and .pyc files recursively."""
    logger.info("Clearing Python cache...")
    count = 0
    for root, dirs, files in os.walk('.'):
        if '__pycache__' in dirs:
            pycache_dir = Path(root) / '__pycache__'
            try:
                shutil.rmtree(pycache_dir)
                count += 1
            except Exception as e:
                logger.error(f"  Failed to remove {pycache_dir}: {e}")
    
    pyc_files = glob.glob('**/*.pyc', recursive=True)
    for pyc_file in pyc_files:
        try:
            os.remove(pyc_file)
        except Exception as e:
            logger.error(f"  Failed to remove {pyc_file}: {e}")
    
    logger.info(f"  Removed {count} __pycache__ directories.")

def clear_vnext_state():
    """Wipe the Vnext-specific state (runs/ and scratchpad)."""
    logger.info("Clearing Vnext state...")
    
    # 1. Clear runs/ directory
    runs_dir = Path("runs")
    if runs_dir.exists():
        try:
            shutil.rmtree(runs_dir)
            logger.info(f"  Deleted: {runs_dir}/")
        except Exception as e:
            logger.error(f"  Failed to delete runs/: {e}")
            
    # 2. Clear scratchpad
    scratchpad = Path("data/scratchpad.md")
    if scratchpad.exists():
        try:
            with open(scratchpad, 'w') as f:
                f.write("# AgentBlack Scratchpad\n\n")
            logger.info(f"  Reset: {scratchpad}")
        except Exception as e:
            logger.error(f"  Failed to reset scratchpad: {e}")
            
    # 3. Clear API keys exhaustion tracker
    api_cache = Path("data/api_keys_status.json")
    if api_cache.exists():
        try:
            os.remove(api_cache)
            logger.info(f"  Reset: {api_cache} (API keys unlocked)")
        except Exception as e:
            logger.error(f"  Failed to reset API key tracker: {e}")

def clear_logs():
    """Truncate all log files."""
    logger.info("Clearing logs...")
    log_patterns = ["*.log", "agent_black.log", "agent_black_enhanced.log"]
    found_logs = []
    for pattern in log_patterns:
        found_logs.extend(glob.glob(pattern))
    
    for log_file in set(found_logs):
        try:
            with open(log_file, 'w') as f:
                pass
            logger.info(f"  Truncated: {log_file}")
        except Exception as e:
            logger.error(f"  Failed to clear {log_file}: {e}")

def clear_tool_history():
    """Clean up all tool history data (todos, reminders, notifications, code snippets, calendar)."""
    logger.info("Clearing tool history...")
    tool_files = [
        "data/reminders.json",
        "data/todo.json",
        "data/notifications.db",
        "data/agent_state.db",
        "data/calendar.db"
    ]
    for f in tool_files:
        p = Path(f)
        if p.exists():
            try:
                os.remove(p)
                logger.info(f"  Deleted tool data: {f}")
            except Exception as e:
                logger.error(f"  Failed to delete {f}: {e}")
                
    tool_dirs = [
        "data/code",
        "data/tasks"
    ]
    for d in tool_dirs:
        p = Path(d)
        if p.exists():
            try:
                shutil.rmtree(p)
                logger.info(f"  Deleted tool directory: {d}/")
            except Exception as e:
                logger.error(f"  Failed to delete {d}/: {e}")
    
    # Clear legacy memory dir
    mem_dir = Path("memory")
    if mem_dir.exists():
        try:
            shutil.rmtree(mem_dir)
            logger.info(f"  Deleted legacy directory: memory/")
        except Exception as e:
            logger.error(f"  Failed to delete memory/: {e}")

def clear_vault():
    """Wipes the cloud Vault entries (Supabase or Firebase) for primary_user."""
    logger.info("Clearing Cloud Vault entries...")

    sa_path = "firebase_service_account.json"
    project_id = "agentblack-5915a"
    sb_url = ""
    sb_key = ""

    if os.path.exists(".env"):
        try:
            with open(".env", "r", encoding="utf-8") as fh:
                for line in fh:
                    if "=" in line and not line.strip().startswith("#"):
                        parts = line.strip().split("=", 1)
                        if len(parts) == 2:
                            k, v = parts[0].strip(), parts[1].strip().strip('"').strip("'")
                            if k == "FIREBASE_SERVICE_ACCOUNT_PATH":
                                sa_path = v
                            elif k == "FIREBASE_PROJECT_ID":
                                project_id = v
                            elif k == "SUPABASE_URL":
                                sb_url = v.rstrip("/")
                            elif k in ("SUPABASE_SECRET_KEY", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_KEY") and not sb_key:
                                sb_key = v
        except Exception as e:
            logger.warning(f"  Failed to read .env for Vault config: {e}")

    if sb_url and sb_key:
        try:
            import requests
            headers = {
                "apikey": sb_key,
                "Authorization": f"Bearer {sb_key}",
            }
            r1 = requests.delete(f"{sb_url}/rest/v1/vault_entries", headers=headers, params={"user_key": "eq.primary_user"}, timeout=15)
            r2 = requests.delete(f"{sb_url}/rest/v1/vault_meta", headers=headers, params={"id": "eq.primary_user"}, timeout=15)
            logger.info(f"  Supabase Vault cleared (entries={r1.status_code}, meta={r2.status_code}).")
        except Exception as e:
            logger.error(f"  Failed to reset Supabase Vault: {e}")
        return

    if not sa_path or not os.path.exists(sa_path):
        logger.warning(f"  Vault credentials not found. Skipping remote Vault reset.")
        return

    try:
        import firebase_admin
        from firebase_admin import credentials, firestore
        
        if not firebase_admin._apps:
            cred = credentials.Certificate(sa_path)
            opts = {"projectId": project_id} if project_id else {}
            firebase_admin.initialize_app(cred, opts)
            
        db = firestore.client()
        vault_ref = db.collection("vault").document("primary_user")
        
        # Delete entries collection documents
        entries_ref = vault_ref.collection("entries")
        entries = entries_ref.get()
        deleted_count = 0
        for entry in entries:
            entry.reference.delete()
            deleted_count += 1
            
        # Delete setup metadata document
        setup_doc = vault_ref.collection("meta").document("setup")
        if setup_doc.get().exists:
            setup_doc.delete()
            
        logger.info(f"  Successfully deleted metadata and {deleted_count} entries from Firestore Vault.")
    except ImportError:
        logger.warning("  firebase-admin is not installed. Skipping remote Firestore reset. Run 'pip install firebase-admin' if needed.")
    except Exception as e:
        logger.error(f"  Failed to reset Firestore Vault: {e}")

def ensure_resources():
    """Ensure essential resources stay active."""
    # Preserving data/sounds is handled implicitly by not deleting it
    sounds_dir = Path("data/sounds")
    if not sounds_dir.exists():
        sounds_dir.mkdir(parents=True, exist_ok=True)
        logger.info("  Created data/sounds/ directory.")

def main():
    print("\n" + "="*40)
    print("      AGENT BLACK VNEXT RESET")
    print("="*40 + "\n")
    
    clear_pycache()
    clear_vnext_state()
    clear_logs()
    clear_tool_history()
    clear_vault()
    ensure_resources()
    
    print("\n" + "="*40)
    print("           RESET COMPLETE")
    print("="*40 + "\n")
    print("AgentBlack is now in a fresh state.")
    print("Run `python main.py chat` to begin.")

if __name__ == "__main__":
    print("WARNING: This will permanently delete all session history, memories, and logs.")
    confirm = input("Are you sure you want to proceed? (y/n): ")
    if confirm.lower() == 'y':
        main()
    else:
        print("Reset cancelled.")