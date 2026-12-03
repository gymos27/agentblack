"""
Formatting utilities for the detailed search agent.
"""
import time
import re
from rich.console import Console
from rich.spinner import Spinner
from rich.theme import Theme
from rich import box
from rich.panel import Panel
from rich.columns import Columns
from typing import Optional, List, Dict, Any
from contextlib import contextmanager
import threading

# Custom theme for consistent output coloring
custom_theme = Theme({
    "info": "cyan",
    "warning": "yellow",
    "danger": "bold red",
    "success": "bold green",
    "title": "bold magenta",
    "subtitle": "italic blue",
    "emphasis": "bold",
    "source": "green",
    "url": "blue underline",
    "wait": "italic yellow",
    "key": "bold cyan",
    "value": "white",
})

@contextmanager
def show_spinner(console, text):
    """
    Context manager to display a spinner with text while an operation is in progress.
    
    Args:
        console: The Rich console object
        text: Text to display next to the spinner
    """
    stop_event = threading.Event()
    spinner = Spinner("dots", text=text)
    
    # Create and start the spinner thread
    def spin():
        while not stop_event.is_set():
            status = spinner.render()
            console.print(f"\r{status}", end="")
            time.sleep(0.1)
            
    spinner_thread = threading.Thread(target=spin)
    try:
        spinner_thread.start()
        yield
    finally:
        # Stop the spinner
        stop_event.set()
        spinner_thread.join()
        console.print("\r" + " " * (console.width), end="\r")  # Clear the line


class OutputFormatter:
    """
    Formatter for the search agent's console output.
    """
    
    def __init__(self, no_color=False):
        """
        Initialize the formatter.
        
        Args:
            no_color: Whether to disable colored output
        """
        self.no_color = no_color
        self.console = Console(highlight=False, theme=custom_theme, no_color=no_color)
        
    def display_header(self, query, engine_type, model_name=None):
        """
        Display a header for the search session.
        
        Args:
            query: The search query
            engine_type: The type of search engine
            model_name: Optional model name to display
        """
        self.console.print(Panel(
            f"[title]Detailed Search Engine[/title]\n\n"
            f"[key]Query:[/key] [value]{query}[/value]\n"
            f"[key]Engine:[/key] [value]{engine_type}[/value]" + 
            (f"\n[key]Model:[/key] [value]{model_name}[/value]" if model_name else ""),
            title="[title]Search[/title]",
            box=box.ROUNDED,
            expand=False
        ))

    def display_progress(self, status_message, progress=None):
        """
        Display a progress indicator.
        
        Args:
            status_message: The current operation being performed
            progress: Optional progress value (0.0 to 1.0)
        """
        self.console.print(f"[wait]⏳ {status_message}...[/wait]")
        
    def display_error(self, error_message):
        """
        Display an error message.
        
        Args:
            error_message: The error message to display
        """
        self.console.print(f"[danger]Error: {error_message}[/danger]")
        
    def display_completion(self, execution_time, failed_searches=0):
        """
        Display completion information.
        
        Args:
            execution_time: The time taken to execute the search
            failed_searches: Number of failed search attempts
        """
        self.console.print(f"[success]✅ Search completed in {execution_time:.2f} seconds[/success]")
        if failed_searches > 0:
            self.console.print(f"[warning]⚠️ {failed_searches} searches failed[/warning]")

    def format_answer(self, answer_text):
        """
        Format and display the answer text.
        
        Args:
            answer_text: The answer text to display
        """
        self.console.print("\n[subtitle]Search Results:[/subtitle]")
        self.console.print(Panel(
            answer_text,
            box=box.ROUNDED,
            expand=False
        ))

    def display_sources(self, sources):
        """
        Display the sources used in the search.
        
        Args:
            sources: List of sources to display
        """
        if not sources:
            return
            
        self.console.print("\n[subtitle]Sources:[/subtitle]")
        
        # Format sources with numbered citations
        for i, source in enumerate(sources, 1):
            title = source.get("title", "Untitled")
            url = source.get("url", source.get("value", "#"))
            self.console.print(f"[emphasis]{i}.[/emphasis] [source]{title}[/source]\n   [url]{url}[/url]")

    def display_search_results(self, results):
        """
        Display search results in a clean, unified format.
        
        Args:
            results: List of search result dictionaries
        """
        if not results:
            self.console.print("[warning]No results found.[/warning]")
            return
            
        # Display the main result content
        main_result = results[0]
        content = main_result.get("content", "No content available.")
        
        self.console.print("\n[subtitle]Search Results:[/subtitle]")
        self.console.print(Panel(
            content,
            box=box.ROUNDED,
            expand=False
        ))
        
        # Display sources if available
        sources = main_result.get("sources", [])
        if sources:
            self.display_sources(sources) 