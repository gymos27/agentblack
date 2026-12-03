"""
Graph-based research agent for detailed search.

Uses the shared KeyManager for per-model key rotation so that exhausting
gemini-3.5-flash on a key doesn't waste gemini-2.5-flash quota on that key.
"""

import os
import time
import re
from typing import Optional

from dotenv import load_dotenv
from langchain_core.messages import AIMessage
from langgraph.types import Send
from langgraph.graph import StateGraph
from langgraph.graph import START, END
from langchain_core.runnables import RunnableConfig
from google.genai import Client

from .state import (
    OverallState,
    QueryGenerationState,
    ReflectionState,
    WebSearchState,
)
from .configuration import Configuration
from .prompts import (
    get_current_date,
    query_writer_instructions,
    web_searcher_instructions,
    reflection_instructions,
    answer_instructions,
)
from langchain_google_genai import ChatGoogleGenerativeAI
from .utils import (
    get_citations,
    get_research_topic,
    insert_citation_markers,
    resolve_urls,
)
from .tools_and_schemas import SearchQueryList, Reflection
from llm.key_manager import get_key_manager

load_dotenv()

# Retry / model settings (4 attempts = 3 retries)
MAX_RETRIES = 4
RETRY_DELAY_QUOTA = 10     # base delay for 429 quota errors (seconds)
RETRY_DELAY_OVERLOAD = 30  # base delay for 503 overload errors (seconds)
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


def _is_retryable_error(error_str: str) -> bool:
    """Check if an error is retryable (quota or overload)."""
    return _is_quota_error(error_str) or _is_overload_error(error_str)


# Nodes
def generate_query(state: OverallState, config: RunnableConfig) -> QueryGenerationState:
    """LangGraph node that generates a search queries based on the User's question."""
    configurable = Configuration.from_runnable_config(config)
    km = get_key_manager()

    # Set fixed initial search query count
    if state.get("initial_search_query_count") is None:
        state["initial_search_query_count"] = 5

    # Format the prompt
    current_date = get_current_date()
    formatted_prompt = query_writer_instructions.format(
        current_date=current_date,
        research_topic=get_research_topic(state["messages"]),
        number_queries=state["initial_search_query_count"],
    )
    
    # Retry loop with key switching
    current_key = km.get_active_key(SEARCH_MODEL)
    result = None
    
    for attempt in range(MAX_RETRIES):
        try:
            llm = ChatGoogleGenerativeAI(
                model=SEARCH_MODEL,
                temperature=1.0,
                max_retries=2,
                api_key=current_key,
            )
            structured_llm = llm.with_structured_output(SearchQueryList)
            
            result = structured_llm.invoke(formatted_prompt)
            break  # Success
        except Exception as e:
            error_message = str(e)
            
            if _is_retryable_error(error_message):
                if attempt < MAX_RETRIES - 1:
                    base_delay = RETRY_DELAY_OVERLOAD if _is_overload_error(error_message) else RETRY_DELAY_QUOTA
                    sleep_time = base_delay + (base_delay * attempt)
                    label = "Server overloaded (503)" if _is_overload_error(error_message) else "API quota hit (429)"
                    print(
                        f"  \033[38;5;214m[ResearchAgent:generate_query] {label}. "
                        f"Retrying in {sleep_time}s... ({attempt + 1}/{MAX_RETRIES})\033[0m"
                    )
                    time.sleep(sleep_time)
                    
                    # Switch keys on quota errors
                    if _is_quota_error(error_message):
                        new_key = km.get_next_key(current_key, SEARCH_MODEL)
                        if new_key != current_key:
                            print(f"  \033[38;5;214m[ResearchAgent] Switching to next API key for {SEARCH_MODEL}\033[0m")
                            current_key = new_key
                    continue
                else:
                    km.mark_key_expired(current_key, SEARCH_MODEL)
                    raise Exception(f"API exhausted after {MAX_RETRIES} retries for generate_query.")
            else:
                raise
    
    if result is None:
        raise Exception("Failed to get a response from the Gemini API.")
        
    return {"query_list": result.query}


def continue_to_web_research(state: QueryGenerationState):
    """LangGraph node that sends the search queries to the web research node."""
    return [
        Send("web_research", {"search_query": search_query, "id": int(idx)})
        for idx, search_query in enumerate(state["query_list"])
    ]


def web_research(state: WebSearchState, config: RunnableConfig) -> OverallState:
    """LangGraph node that performs web research using the native Google Search API tool."""
    configurable = Configuration.from_runnable_config(config)
    km = get_key_manager()
    
    formatted_prompt = web_searcher_instructions.format(
        current_date=get_current_date(),
        research_topic=state["search_query"],
    )

    # Retry loop with key switching
    current_key = km.get_active_key(SEARCH_MODEL)
    client = Client(api_key=current_key)
    response = None
    
    for attempt in range(MAX_RETRIES):
        try:
            response = client.models.generate_content(
                model=SEARCH_MODEL,
                contents=formatted_prompt,
                config={
                    "tools": [{"google_search": {}}],
                    "temperature": 0,
                },
            )
            break  # Success
        except Exception as e:
            error_message = str(e)
            
            if _is_retryable_error(error_message):
                if attempt < MAX_RETRIES - 1:
                    base_delay = RETRY_DELAY_OVERLOAD if _is_overload_error(error_message) else RETRY_DELAY_QUOTA
                    sleep_time = base_delay + (base_delay * attempt)
                    label = "Server overloaded (503)" if _is_overload_error(error_message) else "API quota hit (429)"
                    print(
                        f"  \033[38;5;214m[ResearchAgent:web_research] {label}. "
                        f"Retrying in {sleep_time}s... ({attempt + 1}/{MAX_RETRIES})\033[0m"
                    )
                    time.sleep(sleep_time)
                    
                    if _is_quota_error(error_message):
                        new_key = km.get_next_key(current_key, SEARCH_MODEL)
                        if new_key != current_key:
                            print(f"  \033[38;5;214m[ResearchAgent] Switching to next API key for {SEARCH_MODEL}\033[0m")
                            current_key = new_key
                            client = Client(api_key=current_key)
                    continue
                else:
                    km.mark_key_expired(current_key, SEARCH_MODEL)
                    raise Exception(f"API exhausted after {MAX_RETRIES} retries for web_research.")
            else:
                raise
    
    if response is None:
        raise Exception("Failed to get a response from the Gemini API.")
        
    # resolve the urls to short urls for saving tokens and time
    resolved_urls = resolve_urls(
        response.candidates[0].grounding_metadata.grounding_chunks, state["id"]
    )
    # Gets the citations and adds them to the generated text
    citations = get_citations(response, resolved_urls)
    modified_text, numbered_sources = insert_citation_markers(response.text, citations)
    sources_gathered = [item for citation in citations for item in citation["segments"]]

    return {
        "sources_gathered": sources_gathered,
        "search_query": [state["search_query"]],
        "web_research_result": [modified_text],
    }


def reflection(state: OverallState, config: RunnableConfig) -> ReflectionState:
    """LangGraph node that identifies knowledge gaps and generates potential follow-up queries."""
    # Increment the research loop count
    state["research_loop_count"] = state.get("research_loop_count", 0) + 1
    km = get_key_manager()

    # Format the prompt
    current_date = get_current_date()
    formatted_prompt = reflection_instructions.format(
        current_date=current_date,
        research_topic=get_research_topic(state["messages"]),
        summaries="\n\n---\n\n".join(state["web_research_result"]),
    )
    
    # Retry loop with key switching
    current_key = km.get_active_key(SEARCH_MODEL)
    result = None
    
    for attempt in range(MAX_RETRIES):
        try:
            llm = ChatGoogleGenerativeAI(
                model=SEARCH_MODEL,
                temperature=1.0,
                max_retries=2,
                api_key=current_key,
            )
            result = llm.with_structured_output(Reflection).invoke(formatted_prompt)
            break  # Success
        except Exception as e:
            error_message = str(e)
            
            if _is_retryable_error(error_message):
                if attempt < MAX_RETRIES - 1:
                    base_delay = RETRY_DELAY_OVERLOAD if _is_overload_error(error_message) else RETRY_DELAY_QUOTA
                    sleep_time = base_delay + (base_delay * attempt)
                    label = "Server overloaded (503)" if _is_overload_error(error_message) else "API quota hit (429)"
                    print(
                        f"  \033[38;5;214m[ResearchAgent:reflection] {label}. "
                        f"Retrying in {sleep_time}s... ({attempt + 1}/{MAX_RETRIES})\033[0m"
                    )
                    time.sleep(sleep_time)
                    
                    if _is_quota_error(error_message):
                        new_key = km.get_next_key(current_key, SEARCH_MODEL)
                        if new_key != current_key:
                            print(f"  \033[38;5;214m[ResearchAgent] Switching to next API key for {SEARCH_MODEL}\033[0m")
                            current_key = new_key
                    continue
                else:
                    km.mark_key_expired(current_key, SEARCH_MODEL)
                    raise Exception(f"API exhausted after {MAX_RETRIES} retries for reflection.")
            else:
                raise
    
    if result is None:
        raise Exception("Failed to get a response from the Gemini API.")
    
    return {
        "is_sufficient": result.is_sufficient,
        "knowledge_gap": result.knowledge_gap,
        "follow_up_queries": result.follow_up_queries,
    }


def evaluate_research(
    state: ReflectionState,
    config: RunnableConfig,
) -> OverallState:
    """LangGraph node that evaluates if further research is needed."""
    configurable = Configuration.from_runnable_config(config)
    max_research_loops = configurable.max_research_loops

    # Check if we've reached the maximum number of research loops
    if state["research_loop_count"] >= max_research_loops:
        return {}
    
    # Check if the LLM thinks the research is sufficient
    if state["is_sufficient"] or not state["follow_up_queries"]:
        return {}
    
    # Continue with another research loop
    # We send the follow-up query with the highest priority (first in the list)
    # This could be adapted to generate multiple follow-up queries
    follow_up_query = state["follow_up_queries"][0]
    
    return {"query_list": [follow_up_query]}


def finalize_answer(state: OverallState, config: RunnableConfig):
    """LangGraph node that synthesizes all research into a final answer."""
    km = get_key_manager()
    
    # Format the prompt
    current_date = get_current_date()
    formatted_prompt = answer_instructions.format(
        current_date=current_date,
        research_topic=get_research_topic(state["messages"]),
        summaries="\n\n---\n\n".join(state["web_research_result"]),
    )
    
    # Retry loop with key switching
    current_key = km.get_active_key(SEARCH_MODEL)
    client = Client(api_key=current_key)
    response = None
    
    for attempt in range(MAX_RETRIES):
        try:
            response = client.models.generate_content(
                model=SEARCH_MODEL,
                contents=formatted_prompt,
            )
            break  # Success
        except Exception as e:
            error_message = str(e)
            
            if _is_retryable_error(error_message):
                if attempt < MAX_RETRIES - 1:
                    base_delay = RETRY_DELAY_OVERLOAD if _is_overload_error(error_message) else RETRY_DELAY_QUOTA
                    sleep_time = base_delay + (base_delay * attempt)
                    label = "Server overloaded (503)" if _is_overload_error(error_message) else "API quota hit (429)"
                    print(
                        f"  \033[38;5;214m[ResearchAgent:finalize_answer] {label}. "
                        f"Retrying in {sleep_time}s... ({attempt + 1}/{MAX_RETRIES})\033[0m"
                    )
                    time.sleep(sleep_time)
                    
                    if _is_quota_error(error_message):
                        new_key = km.get_next_key(current_key, SEARCH_MODEL)
                        if new_key != current_key:
                            print(f"  \033[38;5;214m[ResearchAgent] Switching to next API key for {SEARCH_MODEL}\033[0m")
                            current_key = new_key
                            client = Client(api_key=current_key)
                    continue
                else:
                    km.mark_key_expired(current_key, SEARCH_MODEL)
                    raise Exception(f"API exhausted after {MAX_RETRIES} retries for finalize_answer.")
            else:
                raise
    
    if response is None:
        raise Exception("Failed to get a response from the Gemini API.")
        
    # Add the final answer to the messages
    return {"messages": state["messages"] + [AIMessage(content=response.text)]}


def create_graph_for_direct_use():
    """Create and return a LangGraph for direct use in code."""
    # Define the graph
    builder = StateGraph(OverallState)
    
    # Add nodes
    builder.add_node("generate_query", generate_query)
    builder.add_node("web_research", web_research)
    builder.add_node("reflection", reflection)
    builder.add_node("evaluate_research", evaluate_research)
    builder.add_node("finalize_answer", finalize_answer)
    
    # Add edges
    builder.add_edge(START, "generate_query")
    builder.add_conditional_edges(
        "generate_query",
        lambda state: [Send("web_research", {"search_query": search_query, "id": int(idx)}) for idx, search_query in enumerate(state.get("query_list", []))],
        {
            "web_research": lambda x: True,  # Always proceed to web research
        },
    )
    builder.add_edge("web_research", "reflection")
    builder.add_conditional_edges(
        "reflection",
        lambda x: x["is_sufficient"],
        {
            "finalize_answer": lambda x: True,  # Default case - proceed to answer
            "evaluate_research": lambda x: False,  # Not sufficient, may need more research
        },
    )
    builder.add_conditional_edges(
        "evaluate_research",
        lambda x: bool(x.get("query_list")),
        {
            "generate_query": lambda x: True,  # Continue with research using new query
            "finalize_answer": lambda x: False,  # No more queries, proceed to answer
        },
    )
    builder.add_edge("finalize_answer", END)
    
    # Build and return the graph
    return builder.compile() 