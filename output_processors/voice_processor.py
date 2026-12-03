"""
Voice Output Processor - Handles voice output for the Manus Agent
"""

import logging
from typing import Dict, Any, Optional

# Set up module logger
logger = logging.getLogger("manus_agent.output_processors.voice")

class VoiceOutputProcessor:
    """
    Processes voice output for the Manus Agent
    """
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize the voice output processor
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        self.tts_available = False
        self.tts_engine = None
        self._initialize_tts()
        
    def _initialize_tts(self):
        """Initialize text-to-speech if available"""
        try:
            import pyttsx3
            self.tts_engine = pyttsx3.init()
            self.tts_available = True
            
            # Configure voice properties
            rate = self.config.get("voice_rate", 150)
            volume = self.config.get("voice_volume", 1.0)
            
            self.tts_engine.setProperty('rate', rate)
            self.tts_engine.setProperty('volume', volume)
            
            # Try to set a voice
            voices = self.tts_engine.getProperty('voices')
            if voices:
                # Default to first voice
                self.tts_engine.setProperty('voice', voices[0].id)
                
                # Try to find a preferred voice type
                preferred_gender = self.config.get("voice_gender", "female")
                for voice in voices:
                    if (preferred_gender == "female" and "female" in voice.name.lower()) or \
                       (preferred_gender == "male" and "male" in voice.name.lower()):
                        self.tts_engine.setProperty('voice', voice.id)
                        break
            
            logger.info("Text-to-speech initialized")
        except ImportError:
            logger.warning("pyttsx3 library not found. Text-to-speech will be disabled.")
            logger.warning("Try: pip install pyttsx3")
            self.tts_available = False
        except Exception as e:
            logger.error(f"Error initializing TTS engine: {e}")
            self.tts_available = False
    
    def process(self, output_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process voice output
        
        Args:
            output_data: The output data to process
            
        Returns:
            Processed output data
        """
        # Extract text from output data
        text = output_data.get("text", "")
        
        if not text or not isinstance(text, str):
            logger.error("Invalid text for voice output")
            return {"error": "Invalid text for voice output", "type": "voice"}
        
        # Check if TTS is available
        if not self.tts_available or not self.tts_engine:
            logger.warning("Text-to-speech not available")
            return {
                "content": text,
                "type": "voice",
                "spoken": False,
                "error": "Text-to-speech not available"
            }
        
        # Clean text for speech
        speech_text = self._clean_text_for_speech(text)
        
        # Speak the text
        try:
            self.tts_engine.say(speech_text)
            self.tts_engine.runAndWait()
            
            return {
                "content": text,
                "type": "voice",
                "spoken": True,
                "metadata": {
                    "length": len(speech_text),
                    "word_count": len(speech_text.split())
                }
            }
        except Exception as e:
            logger.error(f"Error speaking text: {e}")
            return {
                "content": text,
                "type": "voice",
                "spoken": False,
                "error": f"Error speaking text: {e}"
            }
    
    def _clean_text_for_speech(self, text: str) -> str:
        """
        Clean text for speech output
        
        Args:
            text: Original text
            
        Returns:
            Cleaned text suitable for speech
        """
        # Remove markdown formatting
        import re
        
        # Remove URLs
        text = re.sub(r'https?://\S+', 'URL', text)
        
        # Remove markdown links
        text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
        
        # Remove code blocks
        text = re.sub(r'```[\s\S]*?```', 'Code block omitted', text)
        
        # Remove inline code
        text = re.sub(r'`([^`]+)`', r'\1', text)
        
        # Remove markdown headers
        text = re.sub(r'#{1,6}\s+(.*)', r'\1', text)
        
        # Remove function result markers
        text = re.sub(r'\[Function Result\]', 'Result:', text)
        text = re.sub(r'\[Function Error\]', 'Error:', text)
        
        # Replace bullet points
        text = re.sub(r'^\s*[-*+]\s+', 'Bullet point: ', text, flags=re.MULTILINE)
        
        # Replace numbered lists
        text = re.sub(r'^\s*\d+\.\s+', 'Item: ', text, flags=re.MULTILINE)
        
        # Limit length for speech (avoid very long texts)
        max_length = self.config.get("max_speech_length", 500)
        if len(text) > max_length:
            text = text[:max_length] + "... The response continues but is too long to speak entirely."
        
        return text
