"""
Voice Input Processor - Handles voice input for the Manus Agent
"""

import logging
import os
from typing import Dict, Any, Optional

# Set up module logger
logger = logging.getLogger("manus_agent.input_processors.voice")

class VoiceProcessor:
    """
    Processes voice input for the Manus Agent
    """
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize the voice processor
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        self.speech_recognition_available = False
        self._initialize_speech_recognition()
        
    def _initialize_speech_recognition(self):
        """Initialize speech recognition if available"""
        try:
            import speech_recognition as sr
            self.recognizer = sr.Recognizer()
            self.speech_recognition_available = True
            logger.info("Speech recognition initialized")
        except ImportError:
            logger.warning("SpeechRecognition library not found. Voice input will be disabled.")
            logger.warning("Try: pip install SpeechRecognition PyAudio")
            self.speech_recognition_available = False
    
    def process(self, input_data: Any) -> Dict[str, Any]:
        """
        Process voice input
        
        Args:
            input_data: The voice input to process (can be audio file path or None for microphone)
            
        Returns:
            Processed input data with transcribed text
        """
        if not self.speech_recognition_available:
            return {"error": "Speech recognition not available", "type": "voice"}
        
        try:
            import speech_recognition as sr
            
            # Check if input is a file path or None (for microphone)
            if input_data is None:
                # Use microphone as source
                logger.info("Listening to microphone...")
                with sr.Microphone() as source:
                    self.recognizer.adjust_for_ambient_noise(source)
                    audio = self.recognizer.listen(source)
            elif isinstance(input_data, str) and os.path.isfile(input_data):
                # Use audio file as source
                logger.info(f"Processing audio file: {input_data}")
                with sr.AudioFile(input_data) as source:
                    audio = self.recognizer.record(source)
            else:
                logger.error("Invalid voice input")
                return {"error": "Invalid voice input", "type": "voice"}
            
            # Try to recognize speech using Google Speech Recognition
            try:
                text = self.recognizer.recognize_google(audio)
                logger.info(f"Recognized: {text}")
                
                # Detect language (simple heuristic, can be improved)
                language = self._detect_language(text)
                
                return {
                    "content": text,
                    "type": "voice",
                    "language": language,
                    "metadata": {
                        "length": len(text),
                        "word_count": len(text.split()),
                        "source": "microphone" if input_data is None else "file"
                    }
                }
            except sr.UnknownValueError:
                logger.warning("Google Speech Recognition could not understand audio")
                return {"error": "Could not understand audio", "type": "voice"}
            except sr.RequestError as e:
                logger.error(f"Could not request results from Google Speech Recognition service: {e}")
                return {"error": f"Speech recognition service error: {e}", "type": "voice"}
                
        except Exception as e:
            logger.error(f"Error processing voice input: {e}")
            return {"error": f"Error processing voice input: {e}", "type": "voice"}
    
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
