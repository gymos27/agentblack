"""
State-related types and utilities for the detailed search agent.
"""
from typing import Dict, Any, List, TypedDict, Optional


class OverallState(TypedDict, total=False):
    """State of the overall research graph."""
    
    messages: List[Any]  # Input messages
    web_research_result: List[str]  # Results from web research
    search_query: List[str]  # Search queries
    sources_gathered: List[Dict[str, str]]  # Sources gathered during research
    research_loop_count: int  # Number of research loops completed
    initial_search_query_count: int  # Initial number of search queries
    query_list: List[str]  # List of search queries


class QueryGenerationState(TypedDict, total=False):
    """State for query generation."""
    
    query_list: List[str]  # Generated queries


class WebSearchState(TypedDict, total=False):
    """State for web search."""
    
    search_query: str  # The search query to execute
    id: int  # ID for URL resolution and tracking
    

class ReflectionState(TypedDict, total=False):
    """State for reflection on search results."""
    
    is_sufficient: bool  # Is the information sufficient?
    knowledge_gap: Optional[str]  # Description of knowledge gaps
    follow_up_queries: List[str]  # Follow-up queries for more research
    research_loop_count: int  # Number of research loops completed (for limiting) 