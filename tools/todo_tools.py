"""
Todo Tools - To-do list management tools for the AgentBlack
"""

import logging
import os
import json
from typing import Dict, Any, Optional, List
from pathlib import Path

# Set up module logger
logger = logging.getLogger("agent_black.tools.todo")

class TodoTools:
    """
    To-do list management tools for the AgentBlack
    """
    
    def __init__(self, config: Dict[str, Any], data_path: Path):
        """
        Initialize the todo tools
        
        Args:
            config: Configuration dictionary
            data_path: Path to data directory
        """
        self.config = config
        self.data_path = data_path
        self.todo_file = data_path / "todo.json"
        logger.info("Todo tools initialized")
    
    def view_todo_list(self) -> str:
        """
        View all items in the to-do list
        
        Returns:
            Formatted to-do list as string
        """
        items = self._load_todo_list()
        
        if not items:
            return "Your to-do list is currently empty."
        
        result = "Here's your to-do list:\n"
        for i, item in enumerate(items):
            result += f"{i+1}. {item}\n"
        
        return result.strip()
    
    def add_todo_item(self, item: str) -> str:
        """
        Add a new item to the to-do list
        
        Args:
            item: The item to add
            
        Returns:
            Confirmation message
        """
        if not item or not isinstance(item, str):
            logger.error("Invalid todo item")
            return "Failed to add item: Invalid item"
        
        # Sanitize the item text
        item = item.strip()
        item = ''.join(c for c in item if c.isprintable())
        
        items = self._load_todo_list()
        items.append(item)
        self._save_todo_list(items)
        
        return f"Added '{item}' to your to-do list."
    
    def remove_todo_item(self, item: str) -> str:
        """
        Remove an item from the to-do list with smart matching
        
        Args:
            item: The item to remove
            
        Returns:
            Confirmation message
        """
        if not item or not isinstance(item, str):
            logger.error("Invalid todo item")
            return "Failed to remove item: Invalid item"
        
        # Sanitize the item text
        item = item.strip()
        item = ''.join(c for c in item if c.isprintable() or c in [' '])
        
        items = self._load_todo_list()
        
        # If no items, return early
        if not items:
            return "Your to-do list is empty, so there's nothing to remove."
        
        # Exact match check
        if item in items:
            items.remove(item)
            self._save_todo_list(items)
            return f"Removed '{item}' from your to-do list."
        
        # Case insensitive check
        for existing_item in items[:]:  # Copy the list to avoid modification issues during iteration
            if item.lower() == existing_item.lower():
                items.remove(existing_item)
                self._save_todo_list(items)
                return f"Removed '{existing_item}' from your to-do list."
        
        # Check for meeting-related keywords specially
        if 'meeting' in item.lower():
            for existing_item in items[:]:
                if 'meeting' in existing_item.lower():
                    items.remove(existing_item)
                    self._save_todo_list(items)
                    return f"Removed '{existing_item}' from your to-do list."
        
        # Check for partial matches (keywords)
        item_keywords = set(item.lower().split())
        
        # First look for significant overlap
        best_match = None
        best_match_score = 0
        
        for existing_item in items[:]:
            existing_keywords = set(existing_item.lower().split())
            
            # Direct keyword match - any keyword matches?
            shared_words = item_keywords.intersection(existing_keywords)
            if shared_words and len(shared_words) > 0:
                # Give higher weight to significant words
                significant_words = {'meeting', 'appointment', 'call', 'task', 'project', 'buy', 'get', 'work', 'finish'}
                for word in shared_words:
                    if word in significant_words:
                        items.remove(existing_item)
                        self._save_todo_list(items)
                        return f"Removed '{existing_item}' from your to-do list (matched using keyword '{word}')."
            
            # Calculate overlap score (Jaccard similarity)
            union = item_keywords.union(existing_keywords)
            if union:  # Avoid division by zero
                score = len(shared_words) / len(union)
                if score > best_match_score and score > 0.2:  # Lower threshold for more matches
                    best_match_score = score
                    best_match = existing_item
        
        if best_match:
            items.remove(best_match)
            self._save_todo_list(items)
            return f"Removed '{best_match}' from your to-do list (matched from '{item}')."
        
        return f"Couldn't find '{item}' or anything similar in your to-do list."
    
    def clear_todo_list(self) -> str:
        """
        Clear all items from the to-do list
        
        Returns:
            Confirmation message
        """
        self._save_todo_list([])
        return "Your to-do list has been cleared."
    
    def _load_todo_list(self) -> List[str]:
        """
        Load the to-do list from file
        
        Returns:
            List of to-do items
        """
        if not self.todo_file.exists():
            return []
        
        try:
            with open(self.todo_file, "r", encoding="utf-8") as f:
                items = json.load(f)
            
            # Ensure all items are strings
            items = [str(item) for item in items if item]
            return items
        except Exception as e:
            logger.error(f"Error loading to-do list: {e}")
            return []
    
    def _save_todo_list(self, items: List[str]) -> bool:
        """
        Save the to-do list to file
        
        Args:
            items: List of to-do items
            
        Returns:
            Success status
        """
        try:
            # Ensure data directory exists
            self.data_path.mkdir(exist_ok=True, parents=True)
            
            # Clean items
            clean_items = [item.strip() for item in items if item and item.strip()]
            
            # Save to file
            with open(self.todo_file, "w", encoding="utf-8") as f:
                json.dump(clean_items, f, ensure_ascii=False, indent=2)
            
            return True
        except Exception as e:
            logger.error(f"Error saving to-do list: {e}")
            return False
    
    def get_function_declarations(self) -> list:
        """
        Get function declarations for the LLM
        
        Returns:
            List of function declarations
        """
        return [
            {
                "name": "todo_view_todo_list",
                "description": "View all items in the to-do list. Use when the user asks to see their to-do list.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {},
                    "required": []
                }
            },
            {
                "name": "todo_add_todo_item",
                "description": "Add a new item to the to-do list. Use when the user expresses they want to remember something, e.g., 'I want to buy milk' or 'I need to call mom'.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "item": {
                            "type": "STRING",
                            "description": "The item to add to the to-do list"
                        }
                    },
                    "required": ["item"]
                }
            },
            {
                "name": "todo_remove_todo_item",
                "description": "Remove an item from the to-do list. Use when the user indicates they've completed a task.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "item": {
                            "type": "STRING",
                            "description": "The item to remove from the to-do list"
                        }
                    },
                    "required": ["item"]
                }
            },
            {
                "name": "todo_clear_todo_list",
                "description": "Clear all items from the to-do list. Use when the user asks to clear or delete all to-do items.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {},
                    "required": []
                }
            }
        ]
