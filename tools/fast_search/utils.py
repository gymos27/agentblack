"""
Utility functions for the fast search engine.
"""

from typing import Any, Dict, List
from langchain_core.messages import AnyMessage, AIMessage, HumanMessage


def get_research_topic(messages: List[AnyMessage]) -> str:
    """
    Get the research topic from the messages.
    """
    # check if request has a history and combine the messages into a single string
    if len(messages) == 1:
        research_topic = messages[-1].content
    else:
        research_topic = ""
        for message in messages:
            if isinstance(message, HumanMessage):
                research_topic += f"User: {message.content}\n"
            elif isinstance(message, AIMessage):
                research_topic += f"Assistant: {message.content}\n"
    return research_topic


def resolve_urls(urls_to_resolve: List[Any], id: int) -> Dict[str, str]:
    """
    Create a map of the vertex ai search urls (very long) to a short url with a unique id for each url.
    Ensures each original URL gets a consistent shortened form while maintaining uniqueness.
    """
    prefix = f"https://vertexaisearch.cloud.google.com/id/"
    urls = [site.web.uri for site in urls_to_resolve]

    # Create a dictionary that maps each unique URL to its first occurrence index
    resolved_map = {}
    for idx, url in enumerate(urls):
        if url not in resolved_map:
            resolved_map[url] = f"{prefix}{id}-{idx}"

    return resolved_map


def insert_citation_markers(text, citations_list):
    """
    Inserts citation markers (e.g., [1]) into the text at more natural positions,
    preferably at the end of sentences rather than directly after cited content.
    Returns the modified text along with a deduplicated, numbered list of sources.
    """
    modified_text = text
    source_map = {}
    numbered_sources = []
    next_citation_number = 1

    # Sort citations by end_index descending to avoid index shifting issues
    sorted_citations = sorted(
        citations_list, key=lambda c: c.get("end_index", 0), reverse=True
    )

    for citation in sorted_citations:
        end_index = citation.get("end_index")
        if end_index is None:
            continue

        # Get the first valid source for this citation segment
        primary_source_url = None
        primary_source_title = "Untitled"
        if citation.get("segments"):
            primary_source_url = citation["segments"][0].get("value")
            primary_source_title = citation["segments"][0].get("label", "Untitled")

        if not primary_source_url:
            continue

        # If we haven't seen this URL, add it to our list and assign a number
        if primary_source_url not in source_map:
            source_map[primary_source_url] = next_citation_number
            numbered_sources.append(
                {
                    "number": next_citation_number,
                    "title": primary_source_title,
                    "url": primary_source_url,
                }
            )
            next_citation_number += 1
        
        # Get the marker for the primary source
        marker_number = source_map[primary_source_url]
        
        # Instead of adding citation markers directly in text, 
        # add them as footnotes at the end of paragraphs or sentences
        # Find the end of the sentence or a natural break point
        sentence_end_index = end_index
        found_natural_break = False
        
        # Look for the next period, question mark, exclamation mark, or end of paragraph
        for i in range(end_index, min(end_index + 200, len(modified_text))):
            if i >= len(modified_text):
                break
                
            # Check for end of paragraph
            if modified_text[i] == '\n':
                sentence_end_index = i
                found_natural_break = True
                break
            
            # Check for end of sentence followed by space or newline
            if modified_text[i] in ['.', '!', '?'] and (
                i + 1 >= len(modified_text) or 
                modified_text[i+1] in [' ', '\n']
            ):
                sentence_end_index = i + 1
                found_natural_break = True
                break
        
        # If no natural break found, just use the original end position
        if not found_natural_break:
            sentence_end_index = end_index
        
        # Create an HTML-style hidden footnote
        footnote = f" [{marker_number}]"
        
        # Insert the marker after the end of the sentence rather than directly after cited content
        modified_text = (
            modified_text[:sentence_end_index] + footnote + modified_text[sentence_end_index:]
        )

    # Sort the final source list by number
    numbered_sources.sort(key=lambda s: s["number"])

    return modified_text, numbered_sources


def get_citations(response, resolved_urls_map):
    """
    Extracts citation information from a Gemini model's response.

    This function processes the grounding metadata provided in the response to
    construct a list of citation objects. Each citation object includes the
    start and end indices of the text segment it refers to, and a string
    containing formatted markdown links to the supporting web chunks.

    Args:
        response: The response object from the Gemini model, expected to have
                  a structure including `candidates[0].grounding_metadata`.
                  It also relies on a `resolved_map` being available in its
                  scope to map chunk URIs to resolved URLs.

    Returns:
        list: A list of dictionaries, where each dictionary represents a citation
              and has the following keys:
              - "start_index" (int): The starting character index of the cited
                                     segment in the original text. Defaults to 0
                                     if not specified.
              - "end_index" (int): The character index immediately after the
                                   end of the cited segment (exclusive).
              - "segments" (list[str]): A list of individual markdown-formatted
                                        links for each grounding chunk.
              - "segment_string" (str): A concatenated string of all markdown-
                                        formatted links for the citation.
              Returns an empty list if no valid candidates or grounding supports
              are found, or if essential data is missing.
    """
    citations = []

    # Ensure response and necessary nested structures are present
    if not response or not response.candidates:
        return citations

    candidate = response.candidates[0]
    if (
        not hasattr(candidate, "grounding_metadata")
        or not candidate.grounding_metadata
        or not hasattr(candidate.grounding_metadata, "grounding_supports")
    ):
        return citations

    for support in candidate.grounding_metadata.grounding_supports:
        citation = {}

        # Ensure segment information is present
        if not hasattr(support, "segment") or support.segment is None:
            continue  # Skip this support if segment info is missing

        start_index = (
            support.segment.start_index
            if support.segment.start_index is not None
            else 0
        )

        # Ensure end_index is present to form a valid segment
        if support.segment.end_index is None:
            continue  # Skip if end_index is missing, as it's crucial

        # Add 1 to end_index to make it an exclusive end for slicing/range purposes
        # (assuming the API provides an inclusive end_index)
        citation["start_index"] = start_index
        citation["end_index"] = support.segment.end_index

        citation["segments"] = []
        if (
            hasattr(support, "grounding_chunk_indices")
            and support.grounding_chunk_indices
        ):
            for ind in support.grounding_chunk_indices:
                try:
                    chunk = candidate.grounding_metadata.grounding_chunks[ind]
                    # We no longer use short_url here, just the full URI
                    citation["segments"].append(
                        {
                            "label": chunk.web.title.split(".")[:-1][0] if chunk.web.title else "Untitled",
                            "value": chunk.web.uri,
                        }
                    )
                except (IndexError, AttributeError, NameError):
                    # Handle cases where chunk, web, uri, or resolved_map might be problematic
                    # For simplicity, we'll just skip adding this particular segment link
                    # In a production system, you might want to log this.
                    pass
        citations.append(citation)
    return citations 