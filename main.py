"""
AgentBlack Vnext — Main entry point
Model-native autonomous agent. Single Orchestrator loop.
"""

import os
import sys
import json
import logging
import argparse
from pathlib import Path

# Set up logging — only log to file, keep console clean for chat
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("agent_black.log"),
    ]
)
logger = logging.getLogger("agent_black")

from runtime.orchestrator import Orchestrator
from managers.system_notifier import SystemNotifier


def main():
    """Main entry point for AgentBlack Vnext"""
    known_commands = {"run", "resume", "status", "cancel", "approve", "chat"}
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-") and sys.argv[1] not in known_commands:
        # Backward-compatible: `python main.py "some goal"` maps to run
        sys.argv = [sys.argv[0], "run", " ".join(sys.argv[1:])]

    parser = argparse.ArgumentParser(description="AgentBlack Vnext — Autonomous Terminal Agent")
    parser.add_argument("--api-key", type=str, help="Google API key (or set GOOGLE_API_KEY)")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")

    sub = parser.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="Start a new autonomous session for a goal")
    p_run.add_argument("goal", type=str, help="Goal for the agent to complete")
    p_run.add_argument("--steps", type=int, default=None, help="Max task steps")

    p_resume = sub.add_parser("resume", help="Resume an existing session")
    p_resume.add_argument("session_id", type=str)
    p_resume.add_argument("--steps", type=int, default=None)

    p_status = sub.add_parser("status", help="Show session status")
    p_status.add_argument("session_id", type=str)

    p_cancel = sub.add_parser("cancel", help="Cancel a session")
    p_cancel.add_argument("session_id", type=str)

    p_approve = sub.add_parser("approve", help="Approve or reject a pending approval")
    p_approve.add_argument("approval_id", type=str)
    p_approve.add_argument("--allow", action="store_true", help="Approve")
    p_approve.add_argument("--deny", action="store_true", help="Reject")

    p_chat = sub.add_parser("chat", help="Interactive chat loop (Vnext)")

    args = parser.parse_args()

    # Load env
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    # API keys
    google_key = args.api_key or os.environ.get("GOOGLE_API_KEY")
    if not google_key:
        for i in range(1, 11):
            if os.environ.get(f"GOOGLE_API_KEY_{i}"):
                google_key = os.environ.get(f"GOOGLE_API_KEY_{i}")
                break
    nvidia_key = os.environ.get("NVIDIA_API_KEY")
    config = {
        "api_key": google_key,
        "nvidia_api_key": nvidia_key,
    }

    if args.debug:
        config["debug_mode"] = True
        logger.setLevel(logging.DEBUG)
        # Add console handler only in debug mode
        console = logging.StreamHandler()
        console.setLevel(logging.DEBUG)
        logger.addHandler(console)

    base_path = Path(os.path.dirname(os.path.abspath(__file__)))

    # --- Interactive chat mode (Vnext) ---
    if args.cmd == "chat":
        if not google_key:
            print("Missing GOOGLE_API_KEY. Pass --api-key or set env var.")
            return 2
        system_notifier = SystemNotifier(config)
        orch = Orchestrator(base_path=base_path, config=config, system_notifier=system_notifier)
        try:
            if sys.stdout.encoding and sys.stdout.encoding.lower() not in ('utf-8', 'utf-16'):
                sys.stdout.reconfigure(encoding='utf-8', errors='replace')
            print("\n[AgentBlack Vnext] Initialized. Type 'exit' to quit.\n")
            
            # Create the lifelong interactive chat session
            sid = orch.create_session("Interactive Lifelong Chat Session")
            
            while True:
                try:
                    user_input = input("You: ").strip()
                except (EOFError, KeyboardInterrupt):
                    print("\nBye.")
                    break
                if not user_input or user_input.lower() in ("exit", "quit"):
                    break
                
                # Check if this is a response to a system notification
                if system_notifier.has_active_notifications() and system_notifier.handle_user_input(user_input):
                    if user_input.lower() == "reschedule":
                        user_input = "System Event: The user clicked 'reschedule' on their current notification. Please ask them what new time they would like to reschedule it to."
                    elif user_input.lower() == "snooze":
                        # Snooze always routes to the agent — the agent asks the user how long
                        # Find the active calendar alert context to include in the message
                        active = list(system_notifier.active_notifications.values())
                        alert_id = ""
                        if active and active[0].get("type") == "calendar_alert":
                            alert_id = active[0].get("calendar_alert_id", "")
                        if alert_id:
                            user_input = (
                                f"System Event: The user wants to SNOOZE the calendar alert (alert_id: {alert_id}). "
                                f"Ask the user how long they'd like to snooze it, then call calendar_snooze_alert with their answer."
                            )
                        else:
                            user_input = "System Event: The user wants to snooze the current notification. Ask them how long."
                    else:
                        continue  # Skip sending to LLM for accept/dismiss
                    
                orch.add_user_prompt(sid, user_input)
                def handle_event(etype, payload):
                    if etype == "turn_start":
                        pass # Could show turn number if desired
                    elif etype == "thought":
                        # clean up JSON if model outputted it
                        text = payload.get("text", "").strip()
                        is_final = False
                        if text.startswith("{") and "assistant_response" in text:
                            try:
                                data = json.loads(text)
                                text = data.get("assistant_response", "")
                                if data.get("done", False):
                                    is_final = True
                            except: pass
                        if text and not is_final:
                            print(f"  [Thought] > {text}")
                    elif etype == "tool_call":
                        tool_name = payload.get('name')
                        if tool_name == "run_terminal_command":
                            cmd = payload.get('args', {}).get('command', '')
                            print(f"  [Command] > {cmd}")
                        else:
                            print(f"  [Action]  > Calling {tool_name}...")
                    elif etype == "tool_result":
                        tool_name = payload.get('name')
                        if tool_name == "run_terminal_command":
                            raw = payload.get('raw', {})
                            is_error = False
                            
                            if isinstance(raw, dict):
                                err_msg = raw.get('error')
                                code = raw.get('code')
                                if err_msg or (code is not None and code != 0):
                                    is_error = True
                            
                            if is_error:
                                outstr = str(raw).strip()
                                print(f"  \033[38;5;196m┌── Terminal Error ───────────────────")
                                for line in outstr.split('\n'):
                                    print(f"  │ {line}")
                                print(f"  └──────────────────────────────────────\033[0m")
                        elif tool_name == "web_search":
                            raw = payload.get('raw', '')
                            outstr = str(raw).strip()
                            print(f"\n  \033[32m______________________________________________________________\033[0m\n")
                            for line in outstr.split('\n'):
                                print(f"  {line}")
                            print(f"\n  \033[32m___________________________________________________________\033[0m\n")


                try:
                    result = orch.run(session_id=sid, on_event=handle_event)
                    
                    # Extract clean text — show only the human response
                    text = result.get("text", "")
                    if not text and result.get("status") == "completed":
                        text = "Done."
                    elif not text:
                        text = f"[{result.get('status', 'error')}]"
                    print(f"\nAgentBlack: {text}\n")
                except Exception as e:
                    print(f"\n❌ Error: {e}\n")
        finally:
            system_notifier.stop_notification_thread()
            orch.close()
        return 0

    # --- All other commands ---
    orch = Orchestrator(base_path=base_path, config=config)
    try:
        if args.cmd == "run":
            if not config.get("api_key"):
                print("Missing GOOGLE_API_KEY. Pass --api-key or set env var.")
                return 2
            sid = orch.create_session(args.goal)
            res = orch.run(session_id=sid, max_steps=args.steps)
            print(json.dumps({"session_id": sid, "result": res}, indent=2))
            return 0

        if args.cmd == "resume":
            try:
                res = orch.run(session_id=args.session_id, max_steps=args.steps)
                print(json.dumps({"session_id": args.session_id, "result": res}, indent=2))
                return 0
            except KeyError:
                print(f"Unknown session: {args.session_id}")
                return 2

        if args.cmd == "status":
            try:
                st = orch.status(args.session_id)
                print(json.dumps(st, indent=2))
                return 0
            except KeyError:
                print(f"Unknown session: {args.session_id}")
                return 2

        if args.cmd == "cancel":
            try:
                orch.cancel(args.session_id)
                print(json.dumps({"session_id": args.session_id, "status": "cancelled"}, indent=2))
                return 0
            except KeyError:
                print(f"Unknown session: {args.session_id}")
                return 2

        if args.cmd == "approve":
            if args.allow == args.deny:
                print("Pass exactly one of --allow or --deny.")
                return 2
            try:
                orch.approve(approval_id=args.approval_id, allow=bool(args.allow))
                print(json.dumps({"approval_id": args.approval_id, "status": "approved" if args.allow else "rejected"}, indent=2))
                return 0
            except KeyError:
                print(f"Unknown approval: {args.approval_id}")
                return 2

        print("Unknown command.")
        return 2
    finally:
        orch.close()


if __name__ == "__main__":
    sys.exit(main())
