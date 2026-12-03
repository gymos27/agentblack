"""
Sound Output Processor - Handles sound notifications for the Manus Agent
"""

import os
import time
import logging
import threading
from typing import Dict, Any, Optional
from pathlib import Path

# Set up module logger
logger = logging.getLogger("manus_agent.output_processors.sound")

class SoundOutputProcessor:
    """
    Processes sound output for the Manus Agent
    """
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize the sound output processor
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        self.sound_available = False
        self.current_loop_thread = None
        self.stop_loop = threading.Event()
        self._initialize_sound()
        
    def _initialize_sound(self):
        """Initialize sound playback if available"""
        try:
            from playsound import playsound
            self.playsound = playsound
            self.sound_available = True
            
            # Set up sounds directory
            self.sounds_dir = Path(self.config.get("data_path", "data")) / "sounds"
            self.sounds_dir.mkdir(parents=True, exist_ok=True)
            
            # Copy default notification sound if it doesn't exist
            self.notification_sound = self.sounds_dir / "notification.mp3"
            if not self.notification_sound.exists():
                logger.warning("Default notification sound not found. Please add notification.mp3 to data/sounds/")
            
            logger.info("Sound output processor initialized")
        except ImportError:
            logger.warning("playsound library not found. Sound output will be disabled.")
            logger.warning("Try: pip install playsound")
            self.sound_available = False
        except Exception as e:
            logger.error(f"Error initializing sound processor: {e}")
            self.sound_available = False
    
    def _normalize_path(self, path: str) -> str:
        """
        Normalize path for playsound compatibility
        
        Args:
            path: Path to normalize
            
        Returns:
            Normalized path string
        """
        # Convert path to absolute path with forward slashes
        abs_path = str(Path(path).resolve())
        # Replace backslashes with forward slashes for playsound
        return abs_path.replace('\\', '/')
    
    def _play_sound_loop(self, sound_path: str, interval: float = 2.0):
        """
        Play a sound in a loop until stopped
        
        Args:
            sound_path: Path to the sound file
            interval: Interval between sound plays in seconds
        """
        normalized_path = self._normalize_path(sound_path)
        while not self.stop_loop.is_set():
            try:
                self.playsound(normalized_path)
                time.sleep(interval)  # Wait before playing again
            except Exception as e:
                logger.error(f"Error playing sound: {e}")
                # If we get an error, wait a bit before retrying
                time.sleep(1)
                continue
    
    def start_notification_loop(self) -> bool:
        """
        Start playing the notification sound in a loop
        
        Returns:
            bool: Success status
        """
        if not self.sound_available:
            logger.warning("Sound playback not available")
            return False
            
        if not self.notification_sound.exists():
            logger.error("Notification sound file not found")
            return False
            
        if self.current_loop_thread and self.current_loop_thread.is_alive():
            logger.info("Notification sound already playing")
            return True
            
        # Reset stop flag and start new thread
        self.stop_loop.clear()
        self.current_loop_thread = threading.Thread(
            target=self._play_sound_loop,
            args=(str(self.notification_sound),),
            daemon=True
        )
        self.current_loop_thread.start()
        return True
    
    def stop_notification_loop(self):
        """Stop the currently playing notification loop"""
        if self.current_loop_thread and self.current_loop_thread.is_alive():
            self.stop_loop.set()
            self.current_loop_thread.join(timeout=1)
            self.current_loop_thread = None
    
    def process(self, output_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process sound output
        
        Args:
            output_data: The output data to process
            
        Returns:
            Processed output data
        """
        # Check if this is a notification request
        if output_data.get("type") == "notification":
            should_loop = output_data.get("loop", False)
            
            if should_loop:
                success = self.start_notification_loop()
            else:
                success = self.play_notification()
                
            return {
                "type": "sound",
                "notification_played": success,
                "looping": should_loop
            }
            
        return {"error": "Unsupported sound output type", "type": "sound"}
    
    def play_notification(self) -> bool:
        """
        Play the notification sound once
        
        Returns:
            bool: Success status
        """
        if not self.sound_available:
            logger.warning("Sound playback not available")
            return False
            
        if not self.notification_sound.exists():
            logger.error("Notification sound file not found")
            return False
            
        try:
            normalized_path = self._normalize_path(str(self.notification_sound))
            self.playsound(normalized_path)
            return True
        except Exception as e:
            logger.error(f"Error playing sound: {e}")
            return False 