"""
File Tools - Modernized, robust file management for AgentBlack (vNext)
"""

import logging
import os
import shutil
import glob
import time
from typing import Dict, Any, Optional, List
from pathlib import Path

# Set up module logger
logger = logging.getLogger("agent_black.tools.file")

class FileTools:
    """
    Robust file management tools with semantic naming for AgentBlack.
    """
    
    def __init__(self, config: Dict[str, Any], data_path: Path):
        """
        Initialize the file tools
        
        Args:
            config: Configuration dictionary
            data_path: Path to data directory
        """
        self.config = config
        self.data_path = data_path
        self.allowed_extensions = {
            'text': ['.txt', '.md', '.csv', '.json', '.yaml', '.yml', '.log', '.ini', '.conf'],
            'document': ['.pdf', '.doc', '.docx', '.ppt', '.pptx', '.xls', '.xlsx', '.odt', '.ods', '.odp'],
            'image': ['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.svg', '.webp'],
            'audio': ['.mp3', '.wav', '.ogg', '.flac', '.aac'],
            'video': ['.mp4', '.avi', '.mkv', '.mov', '.webm'],
            'archive': ['.zip', '.tar', '.gz', '.rar', '.7z'],
            'code': ['.py', '.js', '.html', '.css', '.java', '.c', '.cpp', '.h', '.php', '.rb', '.go', '.rs']
        }
        logger.info("Modular File Tools initialized (vNext)")

    def list_files(self, directory: str = None, pattern: str = "*") -> Dict[str, Any]:
        """List files in a directory."""
        try:
            target_dir = directory if directory else str(self.data_path)
            if not os.path.isdir(target_dir):
                return {"error": f"Dir not found: {target_dir}"}
            
            file_paths = glob.glob(os.path.join(target_dir, pattern))
            files = []
            for fp in file_paths:
                if os.path.isfile(fp):
                    stat = os.stat(fp)
                    files.append({
                        "name": os.path.basename(fp),
                        "size": self._format_size(stat.st_size),
                        "extension": os.path.splitext(fp)[1].lower()
                    })
            
            subdirs = [d for d in os.listdir(target_dir) if os.path.isdir(os.path.join(target_dir, d))]
            
            return {
                "directory": target_dir,
                "files": files,
                "subdirectories": subdirs,
                "count": len(files)
            }
        except Exception as e:
            return {"error": str(e)}

    def read_file(self, file_path: str) -> Dict[str, Any]:
        """Read file contents."""
        try:
            if not os.path.isfile(file_path):
                return {"error": f"File not found: {file_path}"}
            
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()
            
            return {
                "file_path": file_path,
                "content": content,
                "size": self._format_size(os.path.getsize(file_path))
            }
        except Exception as e:
            return {"error": str(e)}

    def write_file(self, file_path: str, content: str, append: bool = False) -> Dict[str, Any]:
        """Write content to a file with auto-verification."""
        try:
            # Auto-create directory
            os.makedirs(os.path.dirname(os.path.abspath(file_path)), exist_ok=True)
            
            mode = 'a' if append else 'w'
            with open(file_path, mode, encoding='utf-8') as f:
                f.write(content)
            
            size = os.path.getsize(file_path)
            return {
                "file_path": file_path,
                "success": True,
                "size": self._format_size(size)
            }
        except Exception as e:
            return {"error": str(e)}

    def delete_file(self, file_path: str) -> Dict[str, Any]:
        """Delete a file."""
        try:
            if not os.path.isfile(file_path):
                return {"error": "File not found"}
            os.remove(file_path)
            return {"success": True, "file_path": file_path}
        except Exception as e:
            return {"error": str(e)}

    def copy_file(self, source: str, destination: str) -> Dict[str, Any]:
        """Copy a file."""
        try:
            os.makedirs(os.path.dirname(os.path.abspath(destination)), exist_ok=True)
            shutil.copy2(source, destination)
            return {"success": True, "source": source, "destination": destination}
        except Exception as e:
            return {"error": str(e)}

    def _format_size(self, b: int) -> str:
        for u in ['B', 'KB', 'MB', 'GB']:
            if b < 1024: return f"{b:.1f} {u}"
            b /= 1024
        return f"{b:.1f} TB"

    def get_function_declarations(self) -> list:
        """Simplified declarations for Jarvis."""
        return [
            {
                "name": "list_files",
                "description": "List files and folders.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "directory": {"type": "STRING", "description": "Optional directory path"},
                        "pattern": {"type": "STRING", "description": "Search pattern (e.g. *.md)"}
                    }
                }
            },
            {
                "name": "read_file",
                "description": "Read content from a file.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "file_path": {"type": "STRING"}
                    },
                    "required": ["file_path"]
                }
            },
            {
                "name": "write_file",
                "description": "Create or update a file.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "file_path": {"type": "STRING"},
                        "content": {"type": "STRING"},
                        "append": {"type": "BOOLEAN"}
                    },
                    "required": ["file_path", "content"]
                }
            },
            {
                "name": "delete_file",
                "description": "Permanently remove a file.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "file_path": {"type": "STRING"}
                    },
                    "required": ["file_path"]
                }
            },
            {
                "name": "copy_file",
                "description": "Copy file from source to destination.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "source": {"type": "STRING"},
                        "destination": {"type": "STRING"}
                    },
                    "required": ["source", "destination"]
                }
            }
        ]
