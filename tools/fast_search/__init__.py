"""
Fast search module for Agentblack v5 search capabilities.
"""

from tools.fast_search.async_search_engine import run_search_async
from tools.fast_search.configuration import Configuration

__all__ = [
    "run_search_async",
    "Configuration"
]