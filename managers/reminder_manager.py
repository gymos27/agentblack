"""
Reminder Manager - Handles the business logic for reminders, including storage and retrieval.
"""
import os
import json
import uuid
import datetime
import logging
from typing import Dict, List, Any, Optional, Tuple
from pathlib import Path
import threading
import time # For the background thread sleep
import queue # For communicating triggered reminders
from .recurrence_calculator import RecurrenceCalculator

logger = logging.getLogger("agent_black.managers.reminder_manager") # Updated logger name

# Define Reminder status constants
STATUS_PENDING = "pending"
STATUS_TRIGGERED = "triggered"
STATUS_ACKNOWLEDGED = "acknowledged"
STATUS_CANCELLED = "cancelled"
STATUS_MISSED = "missed"
STATUS_RESCHEDULE_PENDING = "reschedule_pending"
STATUS_COMPLETED = "completed"  # For recurring reminders that have finished
STATUS_PAUSED = "paused"  # For temporarily paused recurring reminders

class Reminder:
    """Data class for a single reminder."""
    def __init__(self, id: str, created_at: datetime.datetime, target_datetime_utc: datetime.datetime, 
                 reminder_text: str, status: str = STATUS_PENDING, original_input_text: Optional[str] = None,
                 is_recurring: bool = False, recurrence_pattern: Optional[Dict[str, Any]] = None,
                 next_occurrence_utc: Optional[datetime.datetime] = None, occurrence_count: int = 0,
                 max_occurrences: Optional[int] = None, end_date_utc: Optional[datetime.datetime] = None,
                 parent_reminder_id: Optional[str] = None, skipped_occurrences: Optional[List[str]] = None):
        self.id = id
        self.created_at = created_at
        self.target_datetime_utc = target_datetime_utc
        self.reminder_text = reminder_text
        self.status = status
        self.original_input_text = original_input_text # Optional: for context or debugging
        self.reschedule_requested = False # Flag to indicate if a reschedule was requested
        
        # Recurring reminder fields
        self.is_recurring = is_recurring
        self.recurrence_pattern = recurrence_pattern
        self.next_occurrence_utc = next_occurrence_utc
        self.occurrence_count = occurrence_count
        self.max_occurrences = max_occurrences
        self.end_date_utc = end_date_utc
        self.parent_reminder_id = parent_reminder_id
        self.skipped_occurrences = skipped_occurrences or []

    def to_dict(self) -> Dict[str, Any]:
        """Serialize Reminder object to a dictionary for JSON storage."""
        data = {
            "id": self.id,
            "created_at": self.created_at.isoformat(),
            "target_datetime_utc": self.target_datetime_utc.isoformat(),
            "reminder_text": self.reminder_text,
            "status": self.status,
            "original_input_text": self.original_input_text,
            "reschedule_requested": self.reschedule_requested,
            # Recurring fields
            "is_recurring": self.is_recurring,
            "recurrence_pattern": self.recurrence_pattern,
            "occurrence_count": self.occurrence_count,
            "max_occurrences": self.max_occurrences,
            "parent_reminder_id": self.parent_reminder_id,
            "skipped_occurrences": self.skipped_occurrences
        }
        
        # Handle datetime fields that might be None
        if self.next_occurrence_utc:
            data["next_occurrence_utc"] = self.next_occurrence_utc.isoformat()
        else:
            data["next_occurrence_utc"] = None
            
        if self.end_date_utc:
            data["end_date_utc"] = self.end_date_utc.isoformat()
        else:
            data["end_date_utc"] = None
            
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Reminder":
        """Deserialize Reminder object from a dictionary."""
        # Handle datetime deserialization
        next_occurrence_utc = None
        if data.get("next_occurrence_utc"):
            next_occurrence_utc = datetime.datetime.fromisoformat(data["next_occurrence_utc"])
            
        end_date_utc = None
        if data.get("end_date_utc"):
            end_date_utc = datetime.datetime.fromisoformat(data["end_date_utc"])
        
        reminder = cls(
            id=data["id"],
            created_at=datetime.datetime.fromisoformat(data["created_at"]),
            target_datetime_utc=datetime.datetime.fromisoformat(data["target_datetime_utc"]),
            reminder_text=data["reminder_text"],
            status=data["status"],
            original_input_text=data.get("original_input_text"),
            # Recurring fields with backwards compatibility
            is_recurring=data.get("is_recurring", False),
            recurrence_pattern=data.get("recurrence_pattern"),
            next_occurrence_utc=next_occurrence_utc,
            occurrence_count=data.get("occurrence_count", 0),
            max_occurrences=data.get("max_occurrences"),
            end_date_utc=end_date_utc,
            parent_reminder_id=data.get("parent_reminder_id"),
            skipped_occurrences=data.get("skipped_occurrences", [])
        )
        # Set optional fields
        reminder.reschedule_requested = data.get("reschedule_requested", False)
        return reminder

class ReminderManager:
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize the ReminderManager.

        Args:
            config: Configuration dictionary. Expects 'data_path' to be defined.
        """
        self.config = config
        self.data_path = Path(config.get("data_path", "data")) 
        self.reminders_file_path = self.data_path / "reminders.json"
        self.reminders: List[Reminder] = []
        self._lock = threading.RLock()
        
        # Initialize queue and threading components first
        self.triggered_reminders_queue = queue.Queue()
        self.stop_event = threading.Event() # To gracefully stop the checker thread
        self.checker_thread = None
        
        # System notifier reference (will be set by AgentBlackCore)
        self.system_notifier = None
        
        # Initialize sound processor
        self.sound_processor = None
        self._initialize_sound_processor()
        
        # Initialize recurrence calculator
        self.recurrence_calculator = RecurrenceCalculator()
        
        # Ensure data directory exists before trying to load
        self._ensure_data_dir_exists()
        
        # Now load reminders from file
        self.load_reminders_from_file()
        
        logger.info(f"ReminderManager initialized. Loaded {len(self.reminders)} reminders from {self.reminders_file_path}")

    def set_system_notifier(self, notifier):
        """Set the system notifier reference"""
        self.system_notifier = notifier
        logger.info("System notifier set for ReminderManager")

    def _ensure_data_dir_exists(self):
        """Ensures the data directory for reminders.json exists."""
        self.data_path.mkdir(parents=True, exist_ok=True)

    def _get_utc_now(self) -> datetime.datetime:
        """Returns the current time in UTC with timezone information."""
        return datetime.datetime.now(datetime.timezone.utc)

    def _initialize_sound_processor(self):
        """Initialize the sound processor for notifications"""
        try:
            from output_processors.sound_processor import SoundOutputProcessor
            self.sound_processor = SoundOutputProcessor(self.config)
            logger.info("Sound processor initialized for reminders")
        except ImportError:
            logger.warning("Could not initialize sound processor. Sound notifications will be disabled.")
            self.sound_processor = None

    def load_reminders_from_file(self):
        """Loads reminders from the JSON file into memory and checks for missed reminders."""
        with self._lock:
            if self.reminders_file_path.exists():
                try:
                    with open(self.reminders_file_path, 'r') as f:
                        reminders_data = json.load(f)
                        self.reminders = [Reminder.from_dict(r_data) for r_data in reminders_data]
                    
                    # Check for reminders that were missed while offline
                    current_utc_time = self._get_utc_now()
                    missed_count = 0
                    for reminder in self.reminders:
                        if (reminder.status == STATUS_PENDING and 
                            reminder.target_datetime_utc <= current_utc_time):
                            reminder.status = STATUS_MISSED
                            missed_count += 1
                            # Queue missed reminders for immediate notification
                            self.triggered_reminders_queue.put(reminder)
                    
                    if missed_count > 0:
                        logger.info(f"Found {missed_count} missed reminders during startup")
                        self.save_reminders_to_file()
                    
                    logger.info(f"Successfully loaded {len(self.reminders)} reminders.")
                except json.JSONDecodeError:
                    logger.error(f"Error decoding JSON from {self.reminders_file_path}. Starting with an empty list.")
                    self.reminders = []
                except Exception as e:
                    logger.error(f"Failed to load reminders from {self.reminders_file_path}: {e}", exc_info=True)
                    self.reminders = []
            else:
                logger.info(f"Reminders file {self.reminders_file_path} not found. Starting with an empty list.")
                self.reminders = []

    def save_reminders_to_file(self):
        """Saves the current list of reminders to the JSON file."""
        with self._lock:
            try:
                with open(self.reminders_file_path, 'w') as f:
                    json.dump([r.to_dict() for r in self.reminders], f, indent=4)
                logger.debug(f"Successfully saved {len(self.reminders)} reminders to {self.reminders_file_path}")
            except Exception as e:
                logger.error(f"Failed to save reminders to {self.reminders_file_path}: {e}")

    def add_reminder(self, target_local_datetime: datetime.datetime, reminder_text: str, original_input_text: Optional[str] = None) -> Optional[Reminder]:
        """
        Adds a new reminder to the system.
        Converts the target local datetime to UTC before storing.

        Args:
            target_local_datetime: The target date and time in the system's local timezone.
            reminder_text: The message for the reminder.
            original_input_text: The user's original phrasing for the reminder (optional).

        Returns:
            The created Reminder object, or None if an error occurred.
        """
        with self._lock:
            try:
                # Ensure target_local_datetime is timezone-aware (assume local if naive)
                if target_local_datetime.tzinfo is None:
                    target_local_datetime = target_local_datetime.astimezone()
                
                target_datetime_utc = target_local_datetime.astimezone(datetime.timezone.utc)
                created_at_utc = self._get_utc_now()

                new_reminder = Reminder(
                    id=str(uuid.uuid4()),
                    created_at=created_at_utc,
                    target_datetime_utc=target_datetime_utc,
                    reminder_text=reminder_text,
                    status=STATUS_PENDING,
                    original_input_text=original_input_text
                )
                self.reminders.append(new_reminder)
                self.save_reminders_to_file()
                logger.info(f"Added reminder: ID '{new_reminder.id}', Text: '{reminder_text}', Target UTC: {target_datetime_utc}")
                return new_reminder
            except Exception as e:
                logger.error(f"Error adding reminder: {e}", exc_info=True)
                return None

    def add_recurring_reminder(self, pattern_data: Dict[str, Any]) -> Optional[Reminder]:
        """
        Adds a new recurring reminder to the system.
        
        Args:
            pattern_data: Dictionary containing all recurring reminder details
            
        Returns:
            The created Reminder object, or None if an error occurred.
        """
        with self._lock:
            try:
                # Extract basic reminder info
                reminder_text = pattern_data["reminder_text"]
                start_datetime = pattern_data["start_datetime"]
                
                # Ensure start_datetime is timezone-aware
                if start_datetime.tzinfo is None:
                    start_datetime = start_datetime.astimezone()
                
                start_datetime_utc = start_datetime.astimezone(datetime.timezone.utc)
                created_at_utc = self._get_utc_now()
                
                # Extract recurrence pattern
                recurrence_pattern = {
                    "type": pattern_data["recurrence_type"],
                    "interval": pattern_data.get("interval", 1),
                    "time_of_day": {
                        "hour": pattern_data["time_hour"],
                        "minute": pattern_data["time_minute"],
                        "second": pattern_data.get("time_second", 0)
                    },
                    "advanced_options": {}
                }
                
                # Add type-specific pattern details
                if pattern_data["recurrence_type"] == "weekly":
                    recurrence_pattern["days_of_week"] = pattern_data.get("days_of_week", [start_datetime.weekday()])
                elif pattern_data["recurrence_type"] == "monthly":
                    recurrence_pattern["day_of_month"] = pattern_data.get("day_of_month", start_datetime.day)
                elif pattern_data["recurrence_type"] == "yearly":
                    recurrence_pattern["month_of_year"] = pattern_data.get("month_of_year", start_datetime.month)
                    recurrence_pattern["day_of_month"] = pattern_data.get("day_of_month", start_datetime.day)
                
                # Add advanced options
                if pattern_data.get("weekdays_only", False):
                    recurrence_pattern["advanced_options"]["weekdays_only"] = True
                if pattern_data.get("skip_holidays", False):
                    recurrence_pattern["advanced_options"]["skip_holidays"] = True
                
                # Handle end conditions
                end_date_utc = None
                max_occurrences = None
                
                end_condition_type = pattern_data.get("end_condition_type", "never")
                if end_condition_type == "until_date":
                    end_year = pattern_data["end_date_year"]
                    end_month = pattern_data["end_date_month"]
                    end_day = pattern_data["end_date_day"]
                    end_date = datetime.datetime(end_year, end_month, end_day, 23, 59, 59)
                    if end_date.tzinfo is None:
                        end_date = end_date.astimezone()
                    end_date_utc = end_date.astimezone(datetime.timezone.utc)
                elif end_condition_type == "after_count":
                    max_occurrences = pattern_data["max_occurrences"]
                
                # Create the recurring reminder
                new_reminder = Reminder(
                    id=str(uuid.uuid4()),
                    created_at=created_at_utc,
                    target_datetime_utc=start_datetime_utc,
                    reminder_text=reminder_text,
                    status=STATUS_PENDING,
                    original_input_text=pattern_data.get("original_input_text"),
                    is_recurring=True,
                    recurrence_pattern=recurrence_pattern,
                    next_occurrence_utc=start_datetime_utc,
                    occurrence_count=0,
                    max_occurrences=max_occurrences,
                    end_date_utc=end_date_utc,
                    parent_reminder_id=None,
                    skipped_occurrences=[]
                )
                
                self.reminders.append(new_reminder)
                self.save_reminders_to_file()
                logger.info(f"Added recurring reminder: ID '{new_reminder.id}', Text: '{reminder_text}', Pattern: {recurrence_pattern['type']}")
                return new_reminder
                
            except Exception as e:
                logger.error(f"Error adding recurring reminder: {e}", exc_info=True)
                return None

    def generate_next_occurrence(self, reminder: Reminder) -> Optional[Reminder]:
        """Generate the next occurrence of a recurring reminder"""
        if not reminder.is_recurring:
            return None
            
        next_time = self.recurrence_calculator.calculate_next_occurrence(reminder, reminder.target_datetime_utc)
        if next_time is None:
            return None
            
        # Create new reminder for next occurrence
        next_reminder = Reminder(
            id=str(uuid.uuid4()),
            created_at=self._get_utc_now(),
            target_datetime_utc=next_time,
            reminder_text=reminder.reminder_text,
            status=STATUS_PENDING,
            original_input_text=reminder.original_input_text,
            is_recurring=True,
            recurrence_pattern=reminder.recurrence_pattern,
            next_occurrence_utc=next_time,
            occurrence_count=reminder.occurrence_count + 1,
            max_occurrences=reminder.max_occurrences,
            end_date_utc=reminder.end_date_utc,
            parent_reminder_id=reminder.parent_reminder_id or reminder.id,
            skipped_occurrences=reminder.skipped_occurrences.copy()
        )
        
        return next_reminder

    def get_due_recurring_reminders(self, current_time_utc: Optional[datetime.datetime] = None) -> List[Reminder]:
        """Get all recurring reminders that are currently due"""
        if current_time_utc is None:
            current_time_utc = self._get_utc_now()
            
        due_recurring = []
        for reminder in self.reminders:
            if (reminder.is_recurring and 
                reminder.status == STATUS_PENDING and 
                reminder.target_datetime_utc <= current_time_utc):
                due_recurring.append(reminder)
                
        return due_recurring

    def get_upcoming_occurrences(self, reminder_id: str, days_ahead: int = 30) -> List[datetime.datetime]:
        """Get upcoming occurrences for a recurring reminder"""
        reminder = self.get_reminder(reminder_id)
        if not reminder or not reminder.is_recurring:
            return []
            
        start_date = self._get_utc_now()
        end_date = start_date + datetime.timedelta(days=days_ahead)
        
        return self.recurrence_calculator.calculate_all_occurrences(reminder, start_date, end_date)

    def modify_recurring_pattern(self, reminder_id: str, new_pattern: Dict[str, Any]) -> bool:
        """Modify the recurrence pattern of an existing reminder"""
        reminder = self.get_reminder(reminder_id)
        if not reminder or not reminder.is_recurring:
            return False
            
        try:
            # Update the pattern
            reminder.recurrence_pattern.update(new_pattern)
            
            # Recalculate next occurrence if needed
            if reminder.status == STATUS_PENDING:
                next_occurrence = self.recurrence_calculator.calculate_next_occurrence(reminder)
                if next_occurrence:
                    reminder.next_occurrence_utc = next_occurrence
                    reminder.target_datetime_utc = next_occurrence
            
            self.save_reminders_to_file()
            logger.info(f"Modified recurring pattern for reminder {reminder_id}")
            return True
            
        except Exception as e:
            logger.error(f"Error modifying recurring pattern: {e}")
            return False

    def pause_recurring_reminder(self, reminder_id: str, until_date: Optional[datetime.datetime] = None) -> bool:
        """Temporarily pause a recurring reminder"""
        reminder = self.get_reminder(reminder_id)
        if not reminder or not reminder.is_recurring:
            return False
            
        reminder.status = STATUS_PAUSED
        if until_date:
            # Store the pause until date in the pattern
            if "pause_until" not in reminder.recurrence_pattern:
                reminder.recurrence_pattern["pause_until"] = until_date.isoformat()
        
        self.save_reminders_to_file()
        logger.info(f"Paused recurring reminder {reminder_id}")
        return True

    def resume_recurring_reminder(self, reminder_id: str) -> bool:
        """Resume a paused recurring reminder"""
        reminder = self.get_reminder(reminder_id)
        if not reminder or not reminder.is_recurring or reminder.status != STATUS_PAUSED:
            return False
            
        reminder.status = STATUS_PENDING
        # Remove pause until date if it exists
        if "pause_until" in reminder.recurrence_pattern:
            del reminder.recurrence_pattern["pause_until"]
            
        # Recalculate next occurrence
        next_occurrence = self.recurrence_calculator.calculate_next_occurrence(reminder)
        if next_occurrence:
            reminder.next_occurrence_utc = next_occurrence
            reminder.target_datetime_utc = next_occurrence
        
        self.save_reminders_to_file()
        logger.info(f"Resumed recurring reminder {reminder_id}")
        return True

    def stop_recurring_reminder(self, reminder_id: str, stop_after_current: bool = True) -> bool:
        """Stop a recurring reminder"""
        reminder = self.get_reminder(reminder_id)
        if not reminder or not reminder.is_recurring:
            return False
            
        if stop_after_current:
            # Mark as completed so no more occurrences are generated
            reminder.status = STATUS_COMPLETED
        else:
            # Cancel immediately
            reminder.status = STATUS_CANCELLED
            
        self.save_reminders_to_file()
        logger.info(f"Stopped recurring reminder {reminder_id}")
        return True

    def skip_next_occurrence(self, reminder_id: str) -> bool:
        """Skip the next occurrence of a recurring reminder"""
        reminder = self.get_reminder(reminder_id)
        if not reminder or not reminder.is_recurring:
            return False
            
        # Calculate next occurrence and skip it
        next_occurrence = self.recurrence_calculator.calculate_next_occurrence(reminder)
        if next_occurrence:
            success = self.recurrence_calculator.skip_occurrence(reminder, next_occurrence)
            if success:
                # Calculate the occurrence after the skipped one
                next_next = self.recurrence_calculator.calculate_next_occurrence(reminder, next_occurrence)
                if next_next:
                    reminder.next_occurrence_utc = next_next
                    reminder.target_datetime_utc = next_next
                
                self.save_reminders_to_file()
                logger.info(f"Skipped next occurrence for reminder {reminder_id}")
                return True
        
        return False

    def get_reminder(self, reminder_id: str) -> Optional[Reminder]:
        """Retrieves a reminder by its ID."""
        with self._lock:
            for r in self.reminders:
                if r.id == reminder_id:
                    return r
            return None

    def get_reminders_by_status(self, status_filter: str) -> List[Reminder]:
        """Retrieves reminders matching a specific status, or all if 'all' is passed."""
        with self._lock:
            if status_filter.lower() == "all":
                return self.reminders.copy()
            return [r for r in self.reminders if r.status == status_filter.lower()]

    def get_due_reminders(self, current_time_utc: Optional[datetime.datetime] = None) -> List[Reminder]:
        """
        Retrieves all pending reminders that are due at or before the current_time_utc.

        Args:
            current_time_utc: The current UTC time. If None, uses self._get_utc_now().

        Returns:
            A list of due Reminder objects.
        """
        with self._lock:
            if current_time_utc is None:
                current_time_utc = self._get_utc_now()
            
            due = [r for r in self.reminders if r.status == STATUS_PENDING and r.target_datetime_utc <= current_time_utc]
            logger.debug(f"Checked for due reminders at {current_time_utc}. Found {len(due)}.")
            return due

    def update_reminder_status(self, reminder_id: str, new_status: str) -> Tuple[bool, str]:
        """
        Updates the status of a specific reminder.

        Args:
            reminder_id: The ID of the reminder to update.
            new_status: The new status string.

        Returns:
            A tuple (success: bool, message: str).
        """
        with self._lock:
            reminder = self.get_reminder(reminder_id)
            valid_statuses = [STATUS_PENDING, STATUS_TRIGGERED, STATUS_ACKNOWLEDGED, STATUS_CANCELLED, STATUS_MISSED, STATUS_RESCHEDULE_PENDING, STATUS_COMPLETED, STATUS_PAUSED]
            if new_status.lower() not in valid_statuses:
                return False, f"Invalid status '{new_status}'. Must be one of {valid_statuses}."

            if reminder:
                old_status = reminder.status
                if old_status == STATUS_CANCELLED and new_status != STATUS_CANCELLED:
                    return False, f"Reminder '{reminder_id}' is already cancelled and cannot be changed to '{new_status}'."
                
                # Stop notification sound if reminder is being acknowledged
                if new_status in [STATUS_ACKNOWLEDGED, STATUS_CANCELLED]:
                    if self.sound_processor:
                        self.sound_processor.stop_notification_loop()
                
                reminder.status = new_status.lower()
                self.save_reminders_to_file()
                logger.info(f"Updated reminder '{reminder_id}' status from '{old_status}' to '{new_status}'.")
                return True, f"Reminder '{reminder_id}' status updated to '{new_status}'."
            else:
                return False, f"Reminder with ID '{reminder_id}' not found."

    # --- Background Reminder Checker ---
    def _reminder_checker_loop(self):
        """The actual loop that runs in the background thread checking for due reminders."""
        check_interval_seconds = self.config.get("reminder_check_interval_seconds", 30)
        logger.info(f"Reminder checker thread started. Interval: {check_interval_seconds}s")
        
        while not self.stop_event.is_set():
            try:
                current_utc_time = self._get_utc_now()
                
                # Check for due one-time reminders
                due_reminders = self.get_due_reminders(current_utc_time)
                
                # Check for due recurring reminders
                due_recurring = self.get_due_recurring_reminders(current_utc_time)
                
                # Process recurring reminders first
                if due_recurring:
                    logger.info(f"Found {len(due_recurring)} due recurring reminder(s).")
                    for reminder in due_recurring:
                        # Update status to triggered
                        self.update_reminder_status(reminder.id, STATUS_TRIGGERED)
                        
                        # Generate next occurrence if reminder should continue
                        if reminder.status not in [STATUS_CANCELLED, STATUS_COMPLETED]:
                            # Check if we should generate more occurrences
                            should_continue = True
                            
                            # Check max occurrences
                            if reminder.max_occurrences and reminder.occurrence_count >= reminder.max_occurrences - 1:
                                should_continue = False
                                reminder.status = STATUS_COMPLETED
                                logger.info(f"Recurring reminder {reminder.id} completed after {reminder.occurrence_count + 1} occurrences")
                            
                            # Check end date
                            if reminder.end_date_utc and current_utc_time >= reminder.end_date_utc:
                                should_continue = False
                                reminder.status = STATUS_COMPLETED
                                logger.info(f"Recurring reminder {reminder.id} completed due to end date")
                            
                            if should_continue:
                                next_reminder = self.generate_next_occurrence(reminder)
                                if next_reminder:
                                    self.reminders.append(next_reminder)
                                    logger.info(f"Generated next occurrence for recurring reminder {reminder.id}: {next_reminder.id}")
                        
                        # Update occurrence count
                        reminder.occurrence_count += 1
                
                if due_reminders or due_recurring:
                    total_due = len(due_reminders) + len(due_recurring)
                    logger.info(f"Found {total_due} due reminder(s) total.")
                    
                    # Create a notification if we have a system notifier
                    if self.system_notifier:
                        # Prepare reminder details for the notification
                        reminder_texts = []
                        reminder_ids = []
                        
                        # Add regular due reminders
                        for reminder in due_reminders:
                            if reminder.status == STATUS_PENDING:
                                # Update reminder status to triggered first
                                self.update_reminder_status(reminder.id, STATUS_TRIGGERED)
                                
                                # Add to lists for notification
                                text_snippet = reminder.reminder_text
                                if len(text_snippet) > 40:
                                    text_snippet = text_snippet[:37] + "..."
                                reminder_texts.append(f"• {text_snippet}")
                                reminder_ids.append(reminder.id)
                        
                        # Add recurring due reminders (these are already marked as triggered above)
                        for reminder in due_recurring:
                            if reminder.status == STATUS_TRIGGERED:
                                # Add to lists for notification
                                text_snippet = reminder.reminder_text
                                if len(text_snippet) > 40:
                                    text_snippet = text_snippet[:37] + "..."
                                
                                # Add recurring indicator (using ASCII-safe symbol)
                                reminder_texts.append(f"• {text_snippet} [R]")
                                reminder_ids.append(reminder.id)
                        
                        if reminder_texts:
                            # Create notification for the system notifier
                            notification = {
                                "id": f"reminder_notification_{int(time.time())}",
                                "type": "reminder",
                                "count": len(reminder_texts),
                                "message": "\n".join(reminder_texts),
                                "reminder_ids": reminder_ids,
                                "play_sound": True,
                                "accept_callback": self._handle_accepted_notification,
                                "dismiss_callback": self._handle_dismissed_notification,
                                "reschedule_callback": self._handle_reschedule_notification
                            }
                            
                            # Add notification to system notifier
                            self.system_notifier.add_notification(notification)
                    else:
                        # Fall back to the old method if no system notifier
                        if self.sound_processor:
                            self.sound_processor.start_notification_loop()
                        
                        # Process regular reminders the old way
                        for reminder in due_reminders:
                            logger.info(f"Reminder '{reminder.id}' ('{reminder.reminder_text[:30]}...') is due and was pending.")
                            if reminder.status == STATUS_PENDING:
                                success, msg = self.update_reminder_status(reminder.id, STATUS_TRIGGERED)
                                if success:
                                    self.triggered_reminders_queue.put(reminder)
                                    logger.info(f"Put reminder '{reminder.id}' into triggered queue.")
                                else:
                                    logger.error(f"Failed to update status to TRIGGERED for due reminder '{reminder.id}': {msg}")
                        
                        # Process recurring reminders the old way
                        for reminder in due_recurring:
                            logger.info(f"Recurring reminder '{reminder.id}' ('{reminder.reminder_text[:30]}...') is due and was triggered.")
                            if reminder.status == STATUS_TRIGGERED:
                                self.triggered_reminders_queue.put(reminder)
                                logger.info(f"Put recurring reminder '{reminder.id}' into triggered queue.")
                
                self.stop_event.wait(timeout=check_interval_seconds)
                
            except Exception as e:
                logger.error(f"Error in reminder checker loop: {e}", exc_info=True)
                self.stop_event.wait(timeout=check_interval_seconds * 2)
        
        # Stop notification sound when checker thread stops
        if self.sound_processor:
            self.sound_processor.stop_notification_loop()
        logger.info("Reminder checker thread stopped.")

    def _handle_accepted_notification(self, notification):
        """Callback for when a reminder notification is accepted"""
        reminder_ids = notification.get("reminder_ids", [])
        
        # Queue all reminders for agent processing
        for reminder_id in reminder_ids:
            reminder = self.get_reminder(reminder_id)
            if reminder and reminder.status == STATUS_TRIGGERED:
                # Put reminder in the queue for agent to handle
                self.triggered_reminders_queue.put(reminder)
                logger.info(f"Queued accepted reminder '{reminder_id}' for agent processing")
    
    def _handle_dismissed_notification(self, notification):
        """Callback for when a reminder notification is dismissed"""
        reminder_ids = notification.get("reminder_ids", [])
        
        # Cancel all reminders
        for reminder_id in reminder_ids:
            success, msg = self.update_reminder_status(reminder_id, STATUS_CANCELLED)
            if success:
                logger.info(f"Dismissed reminder '{reminder_id}'")
            else:
                logger.error(f"Failed to dismiss reminder '{reminder_id}': {msg}")
    
    def _handle_reschedule_notification(self, notification):
        """Callback for when a reminder notification is set for reschedule"""
        reminder_ids = notification.get("reminder_ids", [])
        
        # Mark all reminders as reschedule pending
        for reminder_id in reminder_ids:
            success, msg = self.update_reminder_status(reminder_id, STATUS_RESCHEDULE_PENDING)
            if success:
                # Queue for agent to handle reschedule
                reminder = self.get_reminder(reminder_id)
                if reminder:
                    # Add reschedule flag to the reminder
                    reminder.reschedule_requested = True
                    self.triggered_reminders_queue.put(reminder)
                    logger.info(f"Queued reminder '{reminder_id}' for rescheduling")
            else:
                logger.error(f"Failed to mark reminder '{reminder_id}' for reschedule: {msg}")

    def start_checker_thread(self):
        """Starts the background reminder checker thread if not already running."""
        if self.checker_thread and self.checker_thread.is_alive():
            logger.info("Reminder checker thread already running.")
            return
        
        self.stop_event.clear()
        self.checker_thread = threading.Thread(target=self._reminder_checker_loop, daemon=True)
        self.checker_thread.start()

    def stop_checker_thread(self):
        """Signals the background reminder checker thread to stop and waits for it to join."""
        logger.info("Attempting to stop reminder checker thread...")
        self.stop_event.set()
        if self.checker_thread and self.checker_thread.is_alive():
            self.checker_thread.join(timeout=5) 
            if self.checker_thread.is_alive():
                logger.warning("Reminder checker thread did not stop in time.")
            else:
                logger.info("Reminder checker thread joined successfully.")
        self.checker_thread = None

    def get_triggered_reminder_from_queue(self) -> Optional[Reminder]:
        """Gets a triggered reminder from the queue (non-blocking)."""
        try:
            return self.triggered_reminders_queue.get_nowait()
        except queue.Empty:
            return None

    def delete_acknowledged_reminders(self) -> Dict[str, Any]:
        """
        Deletes all reminders that have the status 'acknowledged'.

        Returns:
            A dictionary with the status and number of reminders deleted.
        """
        with self._lock:
            acknowledged_reminders_count = 0
            reminders_to_keep = []
            for r in self.reminders:
                if r.status == STATUS_ACKNOWLEDGED:
                    acknowledged_reminders_count += 1
                else:
                    reminders_to_keep.append(r)
            
            if acknowledged_reminders_count > 0:
                self.reminders = reminders_to_keep
                self.save_reminders_to_file()
                logger.info(f"Deleted {acknowledged_reminders_count} acknowledged reminders.")
                return {"status": "success", "message": f"Successfully deleted {acknowledged_reminders_count} acknowledged reminder(s)."}
            else:
                logger.info("No acknowledged reminders found to delete.")
                return {"status": "success", "message": "No acknowledged reminders found to delete."}

    # Stub for compatibility with an earlier version of ReminderTools that might have expected this.
    # Actual KB operations should be in MemorySystem.
    def remove_fact_from_knowledge_base(self, fact_text: str, category: Optional[str] = None) -> Tuple[bool, str]:
        logger.warning("remove_fact_from_knowledge_base called on ReminderManager - this is a misconfiguration or outdated call.")
        return False, "Fact removal from KB is not supported by ReminderManager."

logger.info("ReminderManager class defined.") 