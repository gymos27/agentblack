"""
Text Output Processor - Handles text output for the Manus Agent
"""

import logging
from typing import Dict, Any, Optional

# Set up module logger
logger = logging.getLogger("manus_agent.output_processors.text")

class TextOutputProcessor:
    """
    Processes text output for the Manus Agent
    """
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize the text output processor
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        logger.info("Text output processor initialized")
    
    def process(self, output_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process text output
        
        Args:
            output_data: The output data to process
            
        Returns:
            Processed output data
        """
        # ANSI escape codes for colors
        YELLOW = '\033[93m'
        RESET = '\033[0m'

        # Extract text from output data
        text = output_data.get("text", "")
        
        # Basic post-processing
        processed_text = text.strip()

        # Check if the text is a reminder and color it yellow
        if processed_text.startswith("🔔 REMINDER!"):
            processed_text = f"{YELLOW}{processed_text}{RESET}"
        
        # Format function results if available
        function_results = output_data.get("function_results", [])
        if function_results:
            processed_text = self._format_with_function_results(processed_text, function_results)
        
        # Return processed output
        return {
            "content": processed_text,
            "type": "text",
            "metadata": {
                "length": len(processed_text),
                "word_count": len(processed_text.split())
            }
        }
    
    def _format_with_function_results(self, text: str, function_results: list) -> str:
        """
        Format text with function results
        
        Args:
            text: Original text
            function_results: List of function results
            
        Returns:
            Formatted text
        """
        # If text already contains function results, don't modify
        if "[Function Result]" in text:
            return text
        
        result_text = text
        
        # Add function results at the end if not already included
        for func_result in function_results:
            # Support both schemas:
            # 1) {"function": name, "result": {...}}
            # 2) {"tool_name": name, "tool_response": any}
            function_name = (
                func_result.get("function")
                or func_result.get("tool_name")
                or "unknown"
            )
            result = func_result.get("result")
            if result is None:
                result = {"result": func_result.get("tool_response")}
            
            # Skip if result is already in the text
            result_str = str(result.get("result", ""))
            if result_str in text:
                continue
            
            # Add function result
            if isinstance(result, dict) and result.get("error"):
                result_text += f"\n\n[Function Error] {function_name}: {result.get('error')}"
            elif isinstance(result, dict) and "result" in result:
                result_text += f"\n\n[Function Result] {function_name}: {result.get('result')}"
            else:
                # Fallback for non-dict tool_response
                result_text += f"\n\n[Function Result] {function_name}: {result}"
        
        return result_text
