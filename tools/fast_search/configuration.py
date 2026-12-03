import os
from pydantic import BaseModel, Field
from typing import Any, Optional

from langchain_core.runnables import RunnableConfig


class Configuration(BaseModel):
    """The configuration for the Search-V5 engine."""

    # Use gemini-2.5-flash for grounded search calls
    model: str = Field(
        default="gemini-2.5-flash",
        metadata={
            "description": "The name of the language model to use for search operations."
        },
    )

    # Simplified settings for the search engine
    number_of_initial_queries: int = Field(
        default=1,
        metadata={"description": "The number of initial search queries to generate."},
    )
    
    # No refinements in Search-V5
    max_refinements: int = Field(
        default=0,
        metadata={"description": "No refinements in Search-V5"}
    )

    api_key: str = Field(
        default=os.environ.get("GOOGLE_API_KEY"),
        metadata={
            "description": "The API key for the search engine."
        },
    )

    @classmethod
    def from_runnable_config(
        cls, config: Optional[RunnableConfig] = None
    ) -> "Configuration":
        """Create a Configuration instance from a RunnableConfig."""
        configurable = (
            config["configurable"] if config and "configurable" in config else {}
        )

        # Get raw values from environment or config
        raw_values: dict[str, Any] = {
            name: os.environ.get(name.upper(), configurable.get(name))
            for name in cls.model_fields.keys()
        }

        # Filter out None values
        values = {k: v for k, v in raw_values.items() if v is not None}

        return cls(**values)
