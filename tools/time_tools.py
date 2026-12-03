"""
Time Tools - Time-related tools for the AgentBlack
"""

import logging
import datetime
from typing import Dict, Any, Optional

# Set up module logger
logger = logging.getLogger("agent_black.tools.time")

class TimeTools:
    """
    Time-related tools for the AgentBlack Agent
    """
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize the time tools
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        logger.info("Time tools initialized")
    
    def get_current_time(self) -> Dict[str, str]:
        """
        Get the current time and date components for custom formatting
        
        Returns:
            Dictionary with time components
        """
        current_time = datetime.datetime.now()
        return {
            "hour": current_time.strftime("%I"),
            "minute": current_time.strftime("%M"),
            "period": current_time.strftime("%p"),
            "weekday": current_time.strftime("%A"),
            "month": current_time.strftime("%B"),
            "day": current_time.strftime("%d"),
            "year": current_time.strftime("%Y"),
            "full_time": current_time.strftime("%I:%M %p"),
            "full_date": current_time.strftime("%B %d, %Y"),
            "iso_datetime": current_time.strftime("%Y-%m-%d %H:%M:%S")
        }
    
    def get_time_in_timezone(self, timezone: str) -> Dict[str, str]:
        """
        Get the current time in a specific timezone
        
        Args:
            timezone: Timezone name (e.g., "America/New_York", "Europe/London")
            
        Returns:
            Dictionary with time components in the specified timezone
        """
        try:
            import pytz
            
            # Get timezone object
            tz = pytz.timezone(timezone)
            
            # Get current time in timezone
            current_time = datetime.datetime.now(tz)
            
            return {
                "timezone": timezone,
                "hour": current_time.strftime("%I"),
                "minute": current_time.strftime("%M"),
                "period": current_time.strftime("%p"),
                "weekday": current_time.strftime("%A"),
                "month": current_time.strftime("%B"),
                "day": current_time.strftime("%d"),
                "year": current_time.strftime("%Y"),
                "full_time": current_time.strftime("%I:%M %p"),
                "full_date": current_time.strftime("%B %d, %Y"),
                "iso_datetime": current_time.strftime("%Y-%m-%d %H:%M:%S")
            }
            
        except ImportError:
            logger.warning("pytz not installed, timezone conversion not available")
            return {
                "error": "pytz not installed, timezone conversion not available",
                "timezone": timezone
            }
        except Exception as e:
            logger.error(f"Error getting time in timezone {timezone}: {e}")
            return {
                "error": f"Error getting time in timezone {timezone}: {e}",
                "timezone": timezone
            }
    
    def calculate_time_difference(self, start_time: str, end_time: str, 
                                 format: str = "%Y-%m-%d %H:%M:%S") -> Dict[str, Any]:
        """
        Calculate the difference between two times
        
        Args:
            start_time: Start time string
            end_time: End time string
            format: Time format string
            
        Returns:
            Dictionary with time difference components
        """
        try:
            # Parse times
            start = datetime.datetime.strptime(start_time, format)
            end = datetime.datetime.strptime(end_time, format)
            
            # Calculate difference
            diff = end - start
            
            # Extract components
            days = diff.days
            seconds = diff.seconds
            hours = seconds // 3600
            minutes = (seconds % 3600) // 60
            seconds = seconds % 60
            
            # Total values
            total_seconds = diff.total_seconds()
            total_minutes = total_seconds / 60
            total_hours = total_minutes / 60
            
            return {
                "days": days,
                "hours": hours,
                "minutes": minutes,
                "seconds": seconds,
                "total_seconds": total_seconds,
                "total_minutes": total_minutes,
                "total_hours": total_hours,
                "is_negative": diff.total_seconds() < 0
            }
            
        except Exception as e:
            logger.error(f"Error calculating time difference: {e}")
            return {
                "error": f"Error calculating time difference: {e}",
                "start_time": start_time,
                "end_time": end_time,
                "format": format
            }
    
    def get_function_declarations(self) -> list:
        """
        Get function declarations for the LLM
        
        Returns:
            List of function declarations
        """
        return [
            {
                "name": "time_get_current_time",
                "description": "Get the current time and date. Use when the user asks for the time or date.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {},
                    "required": []
                }
            },
            {
                "name": "time_get_time_in_timezone",
                "description": "Get the current time in a specific timezone. Use when the user asks for the time in a different location or timezone.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "timezone": {
                            "type": "STRING",
                            "description": "Timezone name (e.g., 'America/New_York', 'Europe/London', 'Asia/Tokyo')"
                        }
                    },
                    "required": ["timezone"]
                }
            },
            {
                "name": "time_calculate_time_difference",
                "description": "Calculate the difference between two times. Use when the user asks about time duration or difference.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "start_time": {
                            "type": "STRING",
                            "description": "Start time in format 'YYYY-MM-DD HH:MM:SS'"
                        },
                        "end_time": {
                            "type": "STRING",
                            "description": "End time in format 'YYYY-MM-DD HH:MM:SS'"
                        },
                        "format": {
                            "type": "STRING",
                            "description": "Time format string (default: '%Y-%m-%d %H:%M:%S')"
                        }
                    },
                    "required": ["start_time", "end_time"]
                }
            }
        ]
