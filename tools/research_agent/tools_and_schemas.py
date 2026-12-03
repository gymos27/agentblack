"""
Schemas for structured outputs from the detailed search engine.
"""
from typing import List, Optional
from pydantic import BaseModel, Field


class SearchQueryList(BaseModel):
    """Schema for query generation."""
    
    query: List[str] = Field(
        ...,
        description="List of search queries",
    )
    rationale: Optional[str] = Field(
        None,
        description="Rationale for the search queries",
    )


class Reflection(BaseModel):
    """Schema for reflection on search results."""
    
    is_sufficient: bool = Field(
        ...,
        description="Is the information sufficient to answer the user's query?",
    )
    knowledge_gap: Optional[str] = Field(
        None,
        description="Description of the knowledge gap if information is insufficient",
    )
    follow_up_queries: List[str] = Field(
        default_factory=list,
        description="List of follow-up queries to address knowledge gaps",
    ) 