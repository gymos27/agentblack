"""
Text Input Processor - Handles text input for the Manus Agent
"""

import logging
from typing import Dict, Any, Optional

# Set up module logger
logger = logging.getLogger("manus_agent.input_processors.text")

class TextProcessor:
    """
    Processes text input for the Manus Agent
    """
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize the text processor
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        logger.info("Text input processor initialized")
    
    def process(self, input_text: str) -> Dict[str, Any]:
        """
        Process text input
        
        Args:
            input_text: The text input to process
            
        Returns:
            Processed input data
        """
        if not input_text or not isinstance(input_text, str):
            logger.error("Invalid text input")
            return {"error": "Invalid text input"}
        
        # Basic preprocessing
        processed_text = input_text.strip()
        
        # Detect language (simple heuristic, can be improved)
        language = self._detect_language(processed_text)
        
        # Return processed input
        return {
            "content": processed_text,
            "type": "text",
            "language": language,
            "metadata": {
                "length": len(processed_text),
                "word_count": len(processed_text.split())
            }
        }
    
    def _detect_language(self, text: str) -> str:
        """
        Simple language detection (can be replaced with a more sophisticated method)
        
        Args:
            text: Text to detect language for
            
        Returns:
            Detected language code
        """
        # This is a very basic implementation
        # In a production system, use a proper language detection library
        
        # Common words in different languages for basic detection
        language_markers = {
            "en": ["the", "and", "is", "in", "to", "of", "a", "for", "that", "this"],
            "es": ["el", "la", "los", "las", "y", "es", "en", "de", "que", "por"],
            "fr": ["le", "la", "les", "et", "est", "en", "de", "que", "pour", "ce"],
            "de": ["der", "die", "das", "und", "ist", "in", "zu", "von", "für", "dass"],
        }
        
        # Convert to lowercase and split into words
        words = set(text.lower().split())
        
        # Count matches for each language
        scores = {}
        for lang, markers in language_markers.items():
            scores[lang] = sum(1 for word in markers if word in words)
        
        # Find language with highest score
        max_score = 0
        detected_lang = "en"  # Default to English
        
        for lang, score in scores.items():
            if score > max_score:
                max_score = score
                detected_lang = lang
        
        return detected_lang
