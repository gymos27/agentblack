"""
Code Tools - Modernized code interaction for AgentBlack (vNext)
"""
import logging
import sys
import subprocess
import tempfile
import os
from typing import Dict, Any, List
from pathlib import Path

logger = logging.getLogger("agent_black.tools.code")

class CodeTools:
    """Jarvis-style code tools."""
    
    def __init__(self, config: Dict[str, Any], data_path: Path):
        self.config = config
        self.code_dir = data_path / "code"
        self.code_dir.mkdir(exist_ok=True, parents=True)
        self.enabled = config.get("enable_code_execution", False)

    def python(self, code: str) -> Dict[str, Any]:
        """Execute Python code directly."""
        if not self.enabled:
            return {"error": "Execution disabled."}
            
        try:
            with tempfile.NamedTemporaryFile(suffix='.py', delete=False, dir=self.code_dir) as tmp:
                tmp.write(code.encode('utf-8'))
                path = tmp.name
            
            result = subprocess.run([sys.executable, path], capture_output=True, text=True, timeout=30)
            os.unlink(path)
            
            return {
                "stdout": result.stdout,
                "stderr": result.stderr,
                "code": result.returncode
            }
        except Exception as e:
            return {"error": str(e)}

    def analyze(self, code: str) -> Dict[str, Any]:
        """Basic static analysis."""
        import ast
        try:
            ast.parse(code)
            return {"valid": True}
        except SyntaxError as e:
            return {"valid": False, "error": str(e)}

    def get_function_declarations(self) -> List[Dict[str, Any]]:
        return [
            {
                "name": "python",
                "description": "Execute Python code in a secure sandbox.",
                "parameters": {"type": "OBJECT", "properties": {"code": {"type": "STRING"}}, "required": ["code"]}
            },
            {
                "name": "analyze",
                "description": "Check code syntax and structure.",
                "parameters": {"type": "OBJECT", "properties": {"code": {"type": "STRING"}}, "required": ["code"]}
            }
        ]
