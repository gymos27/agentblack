"""
System Tools - Modern system interaction for AgentBlack (vNext)
"""
import logging
import platform
import psutil
import subprocess
from typing import Dict, Any, List

logger = logging.getLogger("agent_black.tools.system")

class SystemTools:
    """Jarvis-style system tools."""
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config

    def get_sys_info(self) -> Dict[str, Any]:
        """Get system details."""
        try:
            mem = psutil.virtual_memory()
            disk = psutil.disk_usage('/')
            return {
                "os": f"{platform.system()} {platform.release()}",
                "cpu": f"{psutil.cpu_percent()}%",
                "memory": f"{mem.percent}% used of {mem.total // (1024**3)}GB",
                "disk": f"{disk.percent}% used of {disk.total // (1024**3)}GB"
            }
        except Exception as e:
            return {"error": str(e)}

    def run_terminal_command(self, command: str) -> Dict[str, Any]:
        """Execute a shell command."""
        if not self.config.get("enable_system_commands", False):
            return {"error": "Commands disabled for security."}
        
        try:
            result = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=30)
            return {
                "output": result.stdout,
                "error": result.stderr,
                "code": result.returncode
            }
        except Exception as e:
            return {"error": str(e)}

    def get_function_declarations(self) -> List[Dict[str, Any]]:
        return [
            {
                "name": "get_sys_info",
                "description": "Get CPU, RAM, and OS information.",
                "parameters": {"type": "OBJECT", "properties": {}}
            },
            {
                "name": "run_terminal_command",
                "description": "Run a terminal command (Jarvis power mode).",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {"command": {"type": "STRING"}},
                    "required": ["command"]
                }
            }
        ]
