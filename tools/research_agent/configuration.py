"""
Configuration for the research agent.
"""
from dataclasses import dataclass
from typing import Dict, Any, List, Optional

from langchain_core.runnables import RunnableConfig


@dataclass
class Configuration:
    """
    Configuration for the research agent.
    """
    reasoning_model: str = "gemini-2.5-flash"
    max_research_loops: int = 3 
    
    @classmethod
    def from_runnable_config(cls, config: RunnableConfig) -> "Configuration":
        """
        Create a Configuration from a RunnableConfig.
        """
        if not config or "configurable" not in config:
            return cls()
        
        configurable = config["configurable"]
        
        # Extract the configuration from the RunnableConfig
        max_research_loops = configurable.get("max_research_loops", 3)
        reasoning_model = configurable.get("reasoning_model", "gemini-2.5-flash")
        
        # Create and return a new Configuration
        return cls(
            max_research_loops=max_research_loops,
            reasoning_model=reasoning_model
        ) 