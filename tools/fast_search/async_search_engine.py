"""
Fast search engine implementation.

This module provides the core functionality for the fast search engine,
using direct web search for rapid results.

Uses the shared KeyManager for per-model key rotation so that exhausting
gemini-3.5-flash on a key doesn't waste gemini-2.5-flash quota on that key.
"""

import asyncio
import time
import os
from typing import List, Dict, Any, Optional

from langchain_core.messages import HumanMessage
from langchain_core.messages import AIMessage
from google.genai import Client

from .configuration import Configuration
from .prompts import web_searcher_instructions, get_current_date
from .utils import resolve_urls, get_citations, insert_citation_markers
from llm.key_manager import get_key_manager

# Retry settings — reduced as per user request (4 attempts = 3 retries)
MAX_RETRIES = 4
SEARCH_MODEL = "gemini-2.5-flash"


def _is_quota_error(error_str: str) -> bool:
    """Check if an error string indicates a quota/rate-limit issue."""
    lower = error_str.lower()
    return any(kw in lower for kw in [
        "429", "quota", "exhausted", "resource has been exhausted",
        "rate limit", "too many requests",
    ])


def _is_overload_error(error_str: str) -> bool:
    """Check if an error string indicates a server overload (503)."""
    lower = error_str.lower()
    return "503" in error_str and any(kw in lower for kw in [
        "unavailable", "overloaded", "high demand", "temporarily",
        "service_unavailable", "server error",
    ])


async def direct_web_research(query: str, config: Configuration) -> Dict:
    """
    Perform a direct web research call for fast results.
    Includes retry logic with key switching on quota exhaustion.
    """
    km = get_key_manager()
    formatted_prompt = web_searcher_instructions.format(
        current_date=get_current_date(),
        research_topic=query,
    )

    current_key = km.get_active_key(SEARCH_MODEL)
    client = Client(api_key=current_key)

    for attempt in range(MAX_RETRIES):
        try:
            response = await asyncio.to_thread(
                client.models.generate_content,
                model=config.model,
                contents=formatted_prompt,
                config={
                    "tools": [{"google_search": {}}],
                    "temperature": 0,
                },
            )
            
            # Resolve URLs and get citations
            resolved_urls = resolve_urls(
                response.candidates[0].grounding_metadata.grounding_chunks, 0
            )
            citations = get_citations(response, resolved_urls)
            
            # Insert numbered citation markers and get the cleaned list of sources
            modified_text, numbered_sources = insert_citation_markers(response.text, citations)

            return {
                "sources_gathered": numbered_sources,
                "search_query": [query],
                "web_research_result": [modified_text],
                "messages": [AIMessage(content=modified_text)],
            }
        except Exception as e:
            err_str = str(e)
            is_quota = _is_quota_error(err_str)
            is_overload = _is_overload_error(err_str)

            if is_quota or is_overload:
                if attempt < MAX_RETRIES - 1:
                    # 503 overload needs longer waits; quota errors use shorter
                    if is_overload:
                        sleep_time = 30 + (30 * attempt)  # 30s, 60s, 90s, 120s ...
                    else:
                        sleep_time = 10 + (20 * attempt)  # 10s, 30s, 50s ...

                    label = "Server overloaded (503)" if is_overload else "API quota hit (429)"
                    print(
                        f"  \033[38;5;214m[FastSearch] {label}. "
                        f"Retrying in {sleep_time}s... ({attempt + 1}/{MAX_RETRIES})\033[0m"
                    )
                    await asyncio.sleep(sleep_time)

                    # Switch keys only on quota errors (503 is server-wide)
                    if is_quota:
                        new_key = km.get_next_key(current_key, SEARCH_MODEL)
                        if new_key != current_key:
                            print(
                                f"  \033[38;5;214m[FastSearch] Switching to next API key for {SEARCH_MODEL}\033[0m"
                            )
                            current_key = new_key
                            client = Client(api_key=current_key)
                    continue
                else:
                    # Last attempt failed — switch key for next caller
                    if is_quota:
                        km.mark_key_expired(current_key, SEARCH_MODEL)
                    # Return a clean message — do NOT send raw 503 text to the LLM
                    print(
                        f"  \033[38;5;196m[FastSearch] All {MAX_RETRIES} retries exhausted for: {query}\033[0m"
                    )
                    return {
                        "sources_gathered": [],
                        "search_query": [query],
                        "web_research_result": [f"Search temporarily unavailable for '{query}'. Will retry later."],
                        "messages": [AIMessage(content=f"Search temporarily unavailable for '{query}'. The search service is experiencing high demand. Please retry this query later.")],
                    }

            # Non-retryable error
            print(f"  \033[38;5;196m[FastSearch] Error during search: {e}\033[0m")
            return {
                "sources_gathered": [],
                "search_query": [query],
                "web_research_result": [f"Error performing search for {query}"],
                "messages": [AIMessage(content=f"Error performing search for {query}: {e}")],
            }

    # Should not reach here, but safety fallback
    return {
        "sources_gathered": [],
        "search_query": [query],
        "web_research_result": [f"Error: all retries exhausted for {query}"],
        "messages": [AIMessage(content=f"Error: all retries exhausted for {query}")],
    }


class FastSearchEngine:
    """
    Fast search engine implementation for rapid, direct web search results.
    """
    
    def __init__(self, config: Configuration):
        """Initialize the search engine with the provided configuration."""
        self.config = config
        self.start_time = time.time()
    
    async def perform_search(self, query: str) -> List[Dict]:
        """Execute search using direct web research"""
        result = await direct_web_research(query, self.config)
        return self.format_results(result)
    
    def format_results(self, raw_results: Dict) -> List[Dict]:
        """
        Format the raw search results into a standardized format.
        """
        formatted_results = []
        
        # If there's a response message, use it to create a result
        if "messages" in raw_results and len(raw_results["messages"]) > 0:
            last_message = raw_results["messages"][-1]
            if isinstance(last_message, AIMessage) and last_message.content:
                # This is our main result with the AI's answer
                formatted_results.append({
                    "title": "Search Results",
                    "snippet": last_message.content[:250] + "..." if len(last_message.content) > 250 else last_message.content,
                    "content": last_message.content,
                    "url": "",
                    "score": 0.9,
                    # Pass the processed sources along with the main result
                    "sources": raw_results.get("sources_gathered", [])
                })
        
        return formatted_results
    
    async def search_pipeline(self, query: str) -> Dict:
        """
        Main search pipeline for fast search
        """
        # Get results from direct search
        results = await self.perform_search(query)
        
        return {
            "results": results,
            "total_time": time.time() - self.start_time
        }

async def run_search_async(query: str, config: Optional[Configuration] = None) -> Dict:
    """
    Run a search with the given query and configuration.
    This is the main entry point for the fast search engine.
    """
    # Use default config if none provided
    if config is None:
        config = Configuration()
    
    # Create and run the search engine
    engine = FastSearchEngine(config)
    return await engine.search_pipeline(query) 