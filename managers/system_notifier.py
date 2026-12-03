"""
System Notifier - Handles system-level notifications separate from the agent's interaction flow
"""
import logging
import threading
import time
import queue
import os
from typing import Dict, Any, Optional, List
from pathlib import Path

logger = logging.getLogger("agent_black.managers.system_notifier")

class SystemNotifier:
    """
    Handles system-level notifications, acting as middleware between 
    system events (like reminders) and the agent's interaction flow.
    """
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize the SystemNotifier.
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        self.notification_queue = queue.Queue()
        self.active_notifications = {}  # Dict to track active notifications by ID
        self.sound_processor = None
        self.stop_event = threading.Event()
        self.notification_thread = None
        self.user_response = None
        self.user_response_event = threading.Event()
        self.core = None  # Reference to the AgentBlackCore instance
        
        # Initialize sound processor
        self._initialize_sound_processor()
        
        # Start the notification processing thread
        self.start_notification_thread()
        
        logger.info("SystemNotifier initialized")
    
    def _initialize_sound_processor(self):
        """Initialize the sound processor for notifications"""
        try:
            from output_processors.sound_processor import SoundOutputProcessor
            self.sound_processor = SoundOutputProcessor(self.config)
            logger.info("Sound processor initialized for system notifications")
        except ImportError:
            logger.warning("Could not initialize sound processor. Sound notifications will be disabled.")
            self.sound_processor = None
    
    def start_notification_thread(self):
        """Start the background thread that processes notifications"""
        if self.notification_thread and self.notification_thread.is_alive():
            logger.info("Notification thread already running")
            return
        
        self.stop_event.clear()
        self.notification_thread = threading.Thread(
            target=self._notification_processor_loop,
            daemon=True
        )
        self.notification_thread.start()
        logger.info("Notification processor thread started")
    
    def stop_notification_thread(self):
        """Stop the notification processor thread"""
        logger.info("Stopping notification processor thread...")
        self.stop_event.set()
        if self.notification_thread and self.notification_thread.is_alive():
            self.notification_thread.join(timeout=5)
            if self.notification_thread.is_alive():
                logger.warning("Notification thread did not stop in time")
            else:
                logger.info("Notification thread stopped successfully")
        self.notification_thread = None
    
    def _notification_processor_loop(self):
        """Background thread that processes notifications from the queue"""
        check_interval_seconds = 0.5  # Check frequently for responsive UI
        
        while not self.stop_event.is_set():
            try:
                # Try to get a notification from the queue (non-blocking)
                try:
                    notification = self.notification_queue.get_nowait()
                    notification_id = notification.get("id", "unknown")
                    
                    # Start sound if notification has sound
                    if notification.get("play_sound", False) and self.sound_processor:
                        # Check if we should play sound once or loop
                        if notification.get("play_sound_once", False):
                            # Play sound once for conflict notifications
                            self.sound_processor.play_notification()
                        else:
                            # Loop sound for regular notifications (like reminders)
                            self.sound_processor.start_notification_loop()
                    
                    # Add to active notifications
                    self.active_notifications[notification_id] = notification
                    
                    # Log the notification
                    # Use ASCII-safe logging to avoid Unicode errors on Windows
                    message_preview = notification.get('message', '')[:100].replace('🚨', '[ALERT]').replace('⏰', '[TIME]').replace('📅', '[EVENT]').replace('🏸', '[SPORT]').replace('👤', '[PERSON]').replace('📌', '[PIN]').replace('✈️', '[TRAVEL]').replace('🏥', '[HEALTH]').replace('🎉', '[SOCIAL]').replace('💼', '[WORK]')
                    logger.info(f"Processing notification: {notification_id} - {message_preview}")
                    
                    # Output the notification to console
                    self._output_notification(notification)
                    
                except queue.Empty:
                    # No notifications in queue, continue checking
                    pass
                
                # We no longer process user responses in the notification thread
                # All user responses are now handled directly in handle_user_input
                # Just clear the event to avoid buildup
                if self.user_response_event.is_set():
                    self.user_response = None
                    self.user_response_event.clear()
                
                # Sleep for a bit before checking again
                time.sleep(check_interval_seconds)
                
            except Exception as e:
                logger.error(f"Error in notification processor loop: {e}", exc_info=True)
                time.sleep(check_interval_seconds * 2)  # Wait longer on error
    
    def _output_notification(self, notification: Dict[str, Any]):
        """Output a notification to the console"""
        # Call the WebSocket broadcast hook if registered
        if hasattr(self, "on_notification_hook") and self.on_notification_hook:
            try:
                self.on_notification_hook(notification)
            except Exception as e:
                logger.error(f"Error executing on_notification_hook: {e}")

        notification_type = notification.get("type", "info")
        message = notification.get("message", "")
        notification_id = notification.get("id", "unknown")
        
        # Format based on notification type
        if notification_type == "reminder":
            # Get count of reminders
            reminder_count = notification.get("count", 1)
            prefix = f"\n🔔 SYSTEM NOTIFICATION: {reminder_count} reminder(s) pending!"
            options = "\n  Type 'accept' to view, 'dismiss' to cancel, or 'reschedule' to change time."
            
            # ANSI color codes for highlighting
            YELLOW = '\033[93m'
            BOLD = '\033[1m'
            RESET = '\033[0m'
            
            formatted_message = f"{YELLOW}{BOLD}{prefix}{RESET}\n{message}{YELLOW}{options}{RESET}"
            print(formatted_message)
        elif notification_type == "calendar_alert":
            CYAN = '\033[96m'
            BOLD = '\033[1m'
            RESET = '\033[0m'
            print(f"\n{CYAN}{BOLD}📅 CALENDAR ALERT{RESET}")
            print(f"{CYAN}{message}{RESET}")
            print(f"{CYAN}  Type: accept | dismiss | snooze{RESET}\n")
        elif notification_type == "error":
            # Special error formatting in a box
            self._print_error_box(message, notification.get("details", None))
        else:
            # Generic notification format
            print(f"\nSYSTEM NOTIFICATION [{notification_type}]: {message}")
    
    def _print_error_box(self, error_message: str, details: str = None):
        """
        Print an error message in a visual box
        
        Args:
            error_message: The main error message
            details: Optional detailed error information
        """
        # Box drawing characters
        TL, TR, BL, BR = '┌', '┐', '└', '┘'
        H, V = '─', '│'
        
        # Get terminal width (default to 80 if can't determine)
        try:
            term_width = os.get_terminal_size().columns
        except:
            term_width = 80
        
        box_width = min(term_width - 2, 80)
        
        # Colors
        RED = '\033[91m'
        BOLD = '\033[1m'
        RESET = '\033[0m'
        
        # Create the box title
        title = f" {RED}{BOLD}SYSTEM ERROR{RESET} "
        clean_title = " SYSTEM ERROR "  # Title without color codes for padding calculation
        
        # Create the box
        print(f"\n{RED}{TL}{H * (box_width - 2)}{TR}{RESET}")
        
        # Title with padding to center
        padding = (box_width - len(clean_title) - 2) // 2
        print(f"{RED}{V}{RESET}{' ' * padding}{title}{' ' * (box_width - 2 - padding - len(clean_title))}{RED}{V}{RESET}")
        print(f"{RED}{V}{H * (box_width - 2)}{V}{RESET}")
        
        # Content lines with word wrap
        def wrap_text(text, width):
            words = text.split()
            lines = []
            current_line = []
            current_length = 0
            
            for word in words:
                if current_length + len(word) + (1 if current_length > 0 else 0) <= width:
                    if current_length > 0:
                        current_length += 1  # space
                    current_length += len(word)
                    current_line.append(word)
                else:
                    lines.append(' '.join(current_line))
                    current_line = [word]
                    current_length = len(word)
                    
            if current_line:
                lines.append(' '.join(current_line))
            return lines
        
        # Print error message with word wrap
        for line in wrap_text(error_message, box_width - 6):
            print(f"{RED}{V}{RESET}  {line}{' ' * (box_width - 4 - len(line))}{RED}{V}{RESET}")
        
        # Print details if provided
        if details:
            print(f"{RED}{V}{' ' * (box_width - 2)}{V}{RESET}")
            print(f"{RED}{V}{RESET}  {BOLD}Details:{RESET}{' ' * (box_width - 11)}{RED}{V}{RESET}")
            for line in wrap_text(details, box_width - 6):
                print(f"{RED}{V}{RESET}  {line}{' ' * (box_width - 4 - len(line))}{RED}{V}{RESET}")
        
        # Bottom of box
        print(f"{RED}{BL}{H * (box_width - 2)}{BR}{RESET}\n")
    
    def _process_user_response(self, response: str):
        """Process user response to notifications"""
        response = response.strip().lower()
        
        # Check if we have any active notifications
        if not self.active_notifications:
            logger.info("No active notifications to respond to")
            return
        
        # Get the first notification ID (we'll use a simple FIFO approach for now)
        try:
            notification_id = next(iter(self.active_notifications))
            notification = self.active_notifications[notification_id]
        except (StopIteration, KeyError):
            # This can happen if the notification was already processed
            logger.info("No active notifications found or notification was already processed")
            return
        
        if response == "accept":
            # Stop the sound and pass the notification to the agent
            if self.sound_processor:
                self.sound_processor.stop_notification_loop()
            
            # Mark the notification as accepted
            notification["status"] = "accepted"
            
            # Handle based on notification type
            if notification["type"] == "reminder":
                # Now the agent can handle the reminder
                logger.info(f"User accepted reminder notification: {notification_id}")
                # Immediately process the reminder instead of just calling the callback
                if notification.get("accept_callback"):
                    notification["accept_callback"](notification)
                    
                # Since we've processed it, we should check and present the triggered reminder immediately
                # instead of waiting for the next iteration
                if self.core and hasattr(self.core, '_check_and_present_triggered_reminders'):
                    reminder_message = self.core._check_and_present_triggered_reminders()
                    if reminder_message and "text" in reminder_message:
                        print("\n" + reminder_message["text"])
            
            # Remove from active notifications - use a try/except to handle cases where it's already been removed
            try:
                del self.active_notifications[notification_id]
            except KeyError:
                logger.debug(f"Notification {notification_id} already removed from active notifications")
            
        elif response == "dismiss":
            # Stop the sound and dismiss the notification
            if self.sound_processor:
                self.sound_processor.stop_notification_loop()
            
            # Mark the notification as dismissed
            notification["status"] = "dismissed"
            
            # Handle based on notification type
            if notification["type"] == "reminder":
                # Cancel the reminder
                logger.info(f"User dismissed reminder notification: {notification_id}")
                # The callback will be responsible for cancelling the reminder
                if notification.get("dismiss_callback"):
                    notification["dismiss_callback"](notification)
            
            # Remove from active notifications - use a try/except to handle cases where it's already been removed
            try:
                del self.active_notifications[notification_id]
            except KeyError:
                logger.debug(f"Notification {notification_id} already removed from active notifications")
            
        elif response == "reschedule":
            # Stop the sound and prepare for rescheduling
            if self.sound_processor:
                self.sound_processor.stop_notification_loop()
            
            # Mark the notification as pending reschedule
            notification["status"] = "reschedule_pending"
            
            # Handle based on notification type
            if notification["type"] == "reminder":
                # Prepare for rescheduling
                logger.info(f"User wants to reschedule reminder: {notification_id}")
                # The callback will be responsible for handling the reschedule
                if notification.get("reschedule_callback"):
                    notification["reschedule_callback"](notification)
            
            # Remove from active notifications - use a try/except to handle cases where it's already been removed
            try:
                del self.active_notifications[notification_id]
            except KeyError:
                logger.debug(f"Notification {notification_id} already removed from active notifications")
            
        elif response == "snooze":
            # For calendar alerts: stop sound and hand off to agent to ask how long
            if self.sound_processor:
                self.sound_processor.stop_notification_loop()
            
            try:
                notification_id = next(iter(self.active_notifications))
                notification = self.active_notifications[notification_id]
            except (StopIteration, KeyError):
                return
            
            notification["status"] = "snooze_pending"
            
            # If this is a calendar alert, pass the snooze intent to the agent
            # The agent will ask the user how long to snooze, then call calendar_snooze_alert
            if notification.get("type") == "calendar_alert":
                alert_id = notification.get("calendar_alert_id", "")
                logger.info(f"User wants to snooze calendar alert: {alert_id}")
                # Inject a system event so the agent takes over the snooze conversation
                notification["snooze_intent"] = True
            
            try:
                del self.active_notifications[notification_id]
            except KeyError:
                pass

        else:
            # Unrecognized response
            logger.info(f"Unrecognized response to notification: {response}")
            print("Unrecognized response. Please type 'accept', 'dismiss', 'snooze', or 'reschedule'.")
    
    def add_notification(self, notification: Dict[str, Any]):
        """
        Add a notification to the queue
        
        Args:
            notification: Dictionary containing notification data:
                - id: Unique identifier
                - type: Notification type (e.g., "reminder")
                - message: Main notification message
                - play_sound: Whether to play sound (default: False)
                - accept_callback: Function to call when accepted
                - dismiss_callback: Function to call when dismissed
                - reschedule_callback: Function to call when rescheduled
        """
        # Add to queue for processing
        self.notification_queue.put(notification)
        logger.info(f"Added notification to queue: {notification.get('id', 'unknown')}")
    
    def has_active_notifications(self) -> bool:
        """Check if there are any active notifications"""
        return len(self.active_notifications) > 0
    
    def handle_user_input(self, user_input: str) -> bool:
        """
        Handle user input for notifications
        
        Args:
            user_input: User input text
            
        Returns:
            bool: True if input was handled by notifier, False otherwise
        """
        # Only try to handle input if there are active notifications
        if not self.active_notifications:
            return False
            
        # If this is an explicit response to a notification (accept, dismiss, reschedule, snooze)
        recognized_commands = ["accept", "dismiss", "reschedule", "snooze"]
        if user_input.strip().lower() in recognized_commands:
            # Process the user response directly
            self._process_user_response(user_input.strip().lower())
            
            # Return immediately after processing
            return True
            
        return False

    def set_core_reference(self, core):
        """Set reference to AgentBlackCore for direct access to core methods"""
        self.core = core
        logger.info("Core reference set in SystemNotifier")

    def add_error_notification(self, message: str, details: str = None):
        """
        Add an error notification to the queue with box formatting
        
        Args:
            message: The main error message
            details: Optional detailed error information
        """
        notification = {
            "id": f"error_{int(time.time())}",
            "type": "error",
            "message": message,
            "details": details,
            "play_sound": True
        }
        self.add_notification(notification)
        logger.error(f"System error notification: {message}")

    def handle_user_input_from_web(self, notification_id: str, action: str, snooze_minutes: Optional[int] = None) -> bool:
        """Process a notification response directly from the web client for a specific notification ID."""
        action = action.strip().lower()
        if notification_id not in self.active_notifications:
            logger.warning(f"Notification {notification_id} not active or already responded to.")
            return False
            
        notification = self.active_notifications[notification_id]
        
        # Stop sound
        if self.sound_processor:
            self.sound_processor.stop_notification_loop()
            
        if action == "accept":
            notification["status"] = "accepted"
            if notification.get("type") == "reminder":
                logger.info(f"User accepted reminder via web: {notification_id}")
                if notification.get("accept_callback"):
                    try:
                        notification["accept_callback"](notification)
                    except Exception as e:
                        logger.error(f"Error calling accept_callback: {e}")
                if self.core and hasattr(self.core, '_check_and_present_triggered_reminders'):
                    try:
                        self.core._check_and_present_triggered_reminders()
                    except Exception as e:
                        logger.error(f"Error in _check_and_present_triggered_reminders: {e}")
            try:
                del self.active_notifications[notification_id]
            except KeyError:
                pass
            return True
            
        elif action == "dismiss":
            notification["status"] = "dismissed"
            if notification.get("type") == "reminder":
                logger.info(f"User dismissed reminder via web: {notification_id}")
                if notification.get("dismiss_callback"):
                    try:
                        notification["dismiss_callback"](notification)
                    except Exception as e:
                        logger.error(f"Error calling dismiss_callback: {e}")
            elif notification.get("type") == "calendar_alert":
                alert_id = notification.get("calendar_alert_id", "")
                logger.info(f"User dismissed calendar alert via web: {alert_id}")
                if self.core and hasattr(self.core, 'calendar_manager') and self.core.calendar_manager:
                    try:
                        self.core.calendar_manager.dismiss_alert(alert_id)
                    except Exception as e:
                        logger.error(f"Error calling calendar_manager.dismiss_alert: {e}")
            try:
                del self.active_notifications[notification_id]
            except KeyError:
                pass
            return True
            
        elif action == "reschedule":
            notification["status"] = "reschedule_pending"
            if notification.get("type") == "reminder":
                logger.info(f"User wants to reschedule reminder via web: {notification_id}")
                if notification.get("reschedule_callback"):
                    try:
                        notification["reschedule_callback"](notification)
                    except Exception as e:
                        logger.error(f"Error calling reschedule_callback: {e}")
            try:
                del self.active_notifications[notification_id]
            except KeyError:
                pass
            return True
            
        elif action == "snooze":
            notification["status"] = "snooze_pending"
            if notification.get("type") == "calendar_alert":
                alert_id = notification.get("calendar_alert_id", "")
                logger.info(f"User wants to snooze calendar alert via web: {alert_id}")
                if snooze_minutes is not None:
                    # Retrieve the calendar manager
                    if self.core and hasattr(self.core, 'calendar_manager') and self.core.calendar_manager:
                        try:
                            self.core.calendar_manager.snooze_alert(alert_id, snooze_minutes)
                            logger.info(f"Snoozed alert {alert_id} for {snooze_minutes} minutes directly.")
                        except Exception as e:
                            logger.error(f"Error calling calendar_manager.snooze_alert: {e}")
                else:
                    # Let the agent take over the conversation
                    notification["snooze_intent"] = True
            try:
                del self.active_notifications[notification_id]
            except KeyError:
                pass
            return True
            
        return False 