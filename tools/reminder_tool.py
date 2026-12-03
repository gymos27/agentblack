"""
Reminder Tools - Tools for setting, managing, and interacting with reminders.
"""
import logging
import datetime
from typing import Dict, Any, Optional, List

logger = logging.getLogger("agent_black.tools.reminder")

class ReminderTools:
    def __init__(self, config: Dict[str, Any], reminder_manager: Any):
        """
        Initialize the ReminderTools.

        Args:
            config: Configuration dictionary.
            reminder_manager: An instance of the ReminderManager.
        """
        self.config = config
        self.reminder_manager = reminder_manager
        logger.info("Reminder tools initialized")

    def set_reminder(self, year: int, month: int, day: int, hour: int, minute: int, second: int, reminder_text: str) -> Dict[str, Any]:
        """
        Sets a new reminder for a specific date and time.
        The agent (LLM) is responsible for calculating the absolute date and time components
        based on the user's natural language request (e.g., "in 5 minutes", "tomorrow at 10 AM").

        Args:
            year: The year for the reminder.
            month: The month for the reminder (1-12).
            day: The day of the month for the reminder.
            hour: The hour for the reminder (0-23).
            minute: The minute for the reminder (0-59).
            second: The second for the reminder (0-59).
            reminder_text: The text content of the reminder.

        Returns:
            A dictionary containing the status of the operation and reminder details if successful.
        """
        try:
            # LLM provides local time components, convert to datetime object
            # It's crucial that the LLM correctly determines these based on current time and user's request.
            target_local_datetime = datetime.datetime(
                int(year), int(month), int(day), 
                int(hour), int(minute), int(second)
            )
        except ValueError as e:
            logger.error(f"Invalid date/time components for reminder: {e}")
            return {"status": "error", "message": f"Invalid date/time provided: {str(e)}"}

        if not reminder_text or not reminder_text.strip():
            return {"status": "error", "message": "Reminder text cannot be empty."}

        # The reminder_manager will handle UTC conversion and storage
        reminder = self.reminder_manager.add_reminder(
            target_local_datetime=target_local_datetime,
            reminder_text=reminder_text.strip()
        )
        if reminder:
            # Convert target_datetime_utc back to a more readable local time string for confirmation
            # This assumes reminder.target_datetime_utc is a datetime object
            # If it's a string, it needs parsing first.
            # For now, let's assume reminder_manager returns it as a datetime object or we fetch it formatted.
            
            # Let's get the reminder again to ensure we have the final stored state, including its ID and UTC time
            stored_reminder = self.reminder_manager.get_reminder(reminder.id)
            if stored_reminder:
                 # Ensure target_datetime_utc is a datetime object
                utc_dt = stored_reminder.target_datetime_utc
                if isinstance(utc_dt, str):
                    utc_dt = datetime.datetime.fromisoformat(utc_dt.replace('Z', '+00:00'))
                
                # Convert UTC to local time for display
                local_dt_display = utc_dt.astimezone(datetime.datetime.now().astimezone().tzinfo)
                
                return {
                    "status": "success", 
                    "message": f"Reminder set: '{stored_reminder.reminder_text}' for {local_dt_display.strftime('%Y-%m-%d %I:%M:%S %p %Z')}. ID: {stored_reminder.id}",
                    "reminder_id": stored_reminder.id,
                    "reminder_text": stored_reminder.reminder_text,
                    "target_time_local_iso": local_dt_display.isoformat()
                }
            else: # Should not happen if add_reminder returned a reminder
                return {"status": "error", "message": "Failed to retrieve reminder details after setting."}
        else:
            return {"status": "error", "message": "Failed to set reminder via reminder manager."}

    def list_reminders(self, status: str = "pending") -> Dict[str, Any]:
        """
        Lists reminders based on their status.

        Args:
            status: The status of reminders to list ("pending", "triggered", "acknowledged", "cancelled", "all"). 
                    Defaults to "pending".

        Returns:
            A dictionary containing a list of reminders or an error message.
        """
        reminders = self.reminder_manager.get_reminders_by_status(status)
        formatted_reminders = []
        for r in reminders:
            utc_dt = r.target_datetime_utc
            if isinstance(utc_dt, str):
                utc_dt = datetime.datetime.fromisoformat(utc_dt.replace('Z', '+00:00'))
            local_dt_display = utc_dt.astimezone(datetime.datetime.now().astimezone().tzinfo)
            
            reminder_info = {
                "id": r.id,
                "text": r.reminder_text,
                "target_time_local": local_dt_display.strftime('%Y-%m-%d %I:%M:%S %p %Z'),
                "status": r.status,
                "is_recurring": getattr(r, 'is_recurring', False)
            }
            
            # Add recurring information if applicable
            if getattr(r, 'is_recurring', False):
                pattern_desc = self._format_recurrence_pattern(getattr(r, 'recurrence_pattern', {}))
                reminder_info["recurrence_pattern"] = pattern_desc
                reminder_info["occurrence_count"] = getattr(r, 'occurrence_count', 0)
            
            formatted_reminders.append(reminder_info)
        
        if not formatted_reminders:
            return {"status": "success", "message": f"No reminders found with status: {status}", "reminders": []}
            
        return {"status": "success", "reminders": formatted_reminders}

    def cancel_reminder(self, reminder_id: str) -> Dict[str, Any]:
        """
        Cancels a pending reminder by its ID.

        Args:
            reminder_id: The unique ID of the reminder to cancel.

        Returns:
            A dictionary confirming the success or failure of the operation.
        """
        success, message = self.reminder_manager.update_reminder_status(reminder_id, "cancelled")
        if success:
            return {"status": "success", "message": message}
        else:
            return {"status": "error", "message": message}
            
    def get_reminder_details(self, reminder_id: str) -> Dict[str, Any]:
        """
        Retrieves the full details of a specific reminder by its ID.

        Args:
            reminder_id: The unique ID of the reminder.

        Returns:
            A dictionary with reminder details or an error message.
        """
        reminder = self.reminder_manager.get_reminder(reminder_id)
        if reminder:
            utc_dt = reminder.target_datetime_utc
            if isinstance(utc_dt, str):
                utc_dt = datetime.datetime.fromisoformat(utc_dt.replace('Z', '+00:00'))
            local_dt_display = utc_dt.astimezone(datetime.datetime.now().astimezone().tzinfo)
            return {
                "status": "success",
                "reminder": {
                    "id": reminder.id,
                    "text": reminder.reminder_text,
                    "target_time_local": local_dt_display.strftime('%Y-%m-%d %I:%M:%S %p %Z'),
                    "status": reminder.status,
                    "created_at": reminder.created_at.isoformat() if isinstance(reminder.created_at, datetime.datetime) else reminder.created_at
                }
            }
        else:
            return {"status": "error", "message": f"Reminder with ID '{reminder_id}' not found."}

    def acknowledge_reminder(self, reminder_id: str) -> Dict[str, Any]:
        """
        Acknowledges a triggered reminder, marking it as seen/dismissed.

        Args:
            reminder_id: The unique ID of the reminder to acknowledge.

        Returns:
            A dictionary confirming the success or failure of the operation.
        """
        reminder = self.reminder_manager.get_reminder(reminder_id)
        if not reminder:
            return {"status": "error", "message": f"Reminder with ID '{reminder_id}' not found."}
        
        if reminder.status != "triggered":
            return {"status": "error", "message": f"Reminder '{reminder_id}' is not currently triggered. Current status: {reminder.status}"}
            
        success, message = self.reminder_manager.update_reminder_status(reminder_id, "acknowledged")
        if success:
            return {"status": "success", "message": message}
        else:
            return {"status": "error", "message": message}

    def delete_acknowledged_reminders(self) -> Dict[str, Any]:
        """
        Deletes all reminders that have been acknowledged.
        This is useful for cleaning up the reminder list.

        Returns:
            A dictionary confirming the operation and the number of reminders deleted.
        """
        return self.reminder_manager.delete_acknowledged_reminders()

    def set_recurring_reminder(self, recurrence_type: str, reminder_text: str, start_year: int, start_month: int, 
                             start_day: int, time_hour: int, time_minute: int, time_second: int = 0,
                             interval: int = 1, days_of_week: Optional[List[int]] = None,
                             end_condition_type: str = "never", end_date_year: Optional[int] = None,
                             end_date_month: Optional[int] = None, end_date_day: Optional[int] = None,
                             max_occurrences: Optional[int] = None, weekdays_only: bool = False,
                             skip_holidays: bool = False) -> Dict[str, Any]:
        """
        Sets a new recurring reminder with specified pattern.
        
        Args:
            recurrence_type: Type of recurrence ("daily", "weekly", "monthly", "yearly")
            reminder_text: The reminder message
            start_year: Year to start the recurring reminder
            start_month: Month to start (1-12)
            start_day: Day to start
            time_hour: Hour for the reminder (0-23)
            time_minute: Minute for the reminder (0-59)
            time_second: Second for the reminder (0-59)
            interval: Interval between occurrences (e.g., every 2 weeks)
            days_of_week: For weekly reminders - list of weekday numbers (0=Monday, 6=Sunday)
            end_condition_type: How the recurrence ends ("never", "until_date", "after_count")
            end_date_year: End year (if until_date)
            end_date_month: End month (if until_date)
            end_date_day: End day (if until_date)
            max_occurrences: Max number of occurrences (if after_count)
            weekdays_only: Skip weekends for daily reminders
            skip_holidays: Skip holidays
            
        Returns:
            Dictionary with operation status and reminder details
        """
        try:
            # Validate recurrence type
            valid_types = ["daily", "weekly", "monthly", "yearly"]
            if recurrence_type not in valid_types:
                return {"status": "error", "message": f"Invalid recurrence type. Must be one of: {valid_types}"}
            
            # Convert interval to integer to handle float inputs from LLM
            try:
                interval = int(interval) if interval is not None else 1
            except (ValueError, TypeError):
                return {"status": "error", "message": "interval must be a valid number"}
            
            # Create start datetime
            try:
                # Convert to integers to handle float inputs from LLM
                start_year = int(start_year)
                start_month = int(start_month)
                start_day = int(start_day)
                time_hour = int(time_hour)
                time_minute = int(time_minute)
                time_second = int(time_second)
                
                start_datetime = datetime.datetime(start_year, start_month, start_day, time_hour, time_minute, time_second)
            except (ValueError, TypeError) as e:
                return {"status": "error", "message": f"Invalid start date/time: {str(e)}"}
            
            if not reminder_text or not reminder_text.strip():
                return {"status": "error", "message": "Reminder text cannot be empty."}
            
            # Prepare pattern data
            pattern_data = {
                "reminder_text": reminder_text.strip(),
                "start_datetime": start_datetime,
                "recurrence_type": recurrence_type,
                "interval": interval,
                "time_hour": time_hour,
                "time_minute": time_minute,
                "time_second": time_second,
                "end_condition_type": end_condition_type,
                "weekdays_only": weekdays_only,
                "skip_holidays": skip_holidays
            }
            
            # Add type-specific data
            if recurrence_type == "weekly" and days_of_week:
                pattern_data["days_of_week"] = days_of_week
            
            # Add end condition data
            if end_condition_type == "until_date":
                if not all([end_date_year, end_date_month, end_date_day]):
                    return {"status": "error", "message": "End date required when end_condition_type is 'until_date'"}
                # Convert to integers to handle float inputs from LLM
                try:
                    end_date_year = int(end_date_year)
                    end_date_month = int(end_date_month)
                    end_date_day = int(end_date_day)
                except (ValueError, TypeError) as e:
                    return {"status": "error", "message": f"Invalid end date: {str(e)}"}
                pattern_data.update({
                    "end_date_year": end_date_year,
                    "end_date_month": end_date_month,
                    "end_date_day": end_date_day
                })
            elif end_condition_type == "after_count":
                # Convert to integer to handle float inputs from LLM
                try:
                    max_occurrences = int(max_occurrences) if max_occurrences is not None else None
                except (ValueError, TypeError):
                    return {"status": "error", "message": "max_occurrences must be a valid number"}
                if not max_occurrences or max_occurrences < 1:
                    return {"status": "error", "message": "max_occurrences must be >= 1 when end_condition_type is 'after_count'"}
                pattern_data["max_occurrences"] = max_occurrences
            
            # Create the recurring reminder
            reminder = self.reminder_manager.add_recurring_reminder(pattern_data)
            
            if reminder:
                # Format response
                utc_dt = reminder.target_datetime_utc
                if isinstance(utc_dt, str):
                    utc_dt = datetime.datetime.fromisoformat(utc_dt.replace('Z', '+00:00'))
                local_dt_display = utc_dt.astimezone(datetime.datetime.now().astimezone().tzinfo)
                
                # Create pattern description
                pattern_desc = self._format_recurrence_pattern(reminder.recurrence_pattern)
                
                return {
                    "status": "success",
                    "message": f"Recurring reminder set: '{reminder.reminder_text}' - {pattern_desc}. Starts: {local_dt_display.strftime('%Y-%m-%d %I:%M:%S %p %Z')}. ID: {reminder.id}",
                    "reminder_id": reminder.id,
                    "reminder_text": reminder.reminder_text,
                    "pattern": pattern_desc,
                    "start_time_local": local_dt_display.strftime('%Y-%m-%d %I:%M:%S %p %Z')
                }
            else:
                return {"status": "error", "message": "Failed to create recurring reminder"}
                
        except Exception as e:
            logger.error(f"Error setting recurring reminder: {e}", exc_info=True)
            return {"status": "error", "message": f"Error creating recurring reminder: {str(e)}"}

    def list_recurring_reminders(self, status: str = "active") -> Dict[str, Any]:
        """
        Lists recurring reminders based on their status.
        
        Args:
            status: Filter by status - "active", "paused", "completed", "all"
            
        Returns:
            Dictionary with list of recurring reminders
        """
        try:
            all_reminders = self.reminder_manager.get_reminders_by_status("all")
            recurring_reminders = [r for r in all_reminders if r.is_recurring]
            
            # Filter by status
            if status != "all":
                if status == "active":
                    recurring_reminders = [r for r in recurring_reminders if r.status in ["pending", "triggered"]]
                elif status == "paused":
                    recurring_reminders = [r for r in recurring_reminders if r.status == "paused"]
                elif status == "completed":
                    recurring_reminders = [r for r in recurring_reminders if r.status in ["completed", "cancelled"]]
                else:
                    return {"status": "error", "message": f"Invalid status filter. Use: active, paused, completed, all"}
            
            formatted_reminders = []
            for r in recurring_reminders:
                utc_dt = r.target_datetime_utc
                if isinstance(utc_dt, str):
                    utc_dt = datetime.datetime.fromisoformat(utc_dt.replace('Z', '+00:00'))
                local_dt_display = utc_dt.astimezone(datetime.datetime.now().astimezone().tzinfo)
                
                pattern_desc = self._format_recurrence_pattern(r.recurrence_pattern)
                
                # Get next occurrences
                upcoming = self.reminder_manager.get_upcoming_occurrences(r.id, 7)  # Next week
                next_occurrence = None
                if upcoming:
                    next_utc = upcoming[0]
                    next_occurrence = next_utc.astimezone(datetime.datetime.now().astimezone().tzinfo).strftime('%Y-%m-%d %I:%M:%S %p %Z')
                
                formatted_reminders.append({
                    "id": r.id,
                    "text": r.reminder_text,
                    "pattern": pattern_desc,
                    "status": r.status,
                    "occurrence_count": r.occurrence_count,
                    "next_occurrence": next_occurrence,
                    "start_time_local": local_dt_display.strftime('%Y-%m-%d %I:%M:%S %p %Z')
                })
            
            if not formatted_reminders:
                return {"status": "success", "message": f"No recurring reminders found with status: {status}", "reminders": []}
            
            return {"status": "success", "reminders": formatted_reminders}
            
        except Exception as e:
            logger.error(f"Error listing recurring reminders: {e}", exc_info=True)
            return {"status": "error", "message": f"Error listing recurring reminders: {str(e)}"}

    def show_recurring_schedule(self, reminder_id: str, days_ahead: int = 30) -> Dict[str, Any]:
        """
        Show upcoming occurrences for a recurring reminder.
        
        Args:
            reminder_id: The unique ID of the recurring reminder
            days_ahead: Number of days to look ahead (default: 30)
            
        Returns:
            Dictionary with upcoming occurrences
        """
        try:
            reminder = self.reminder_manager.get_reminder(reminder_id)
            if not reminder:
                return {"status": "error", "message": f"Reminder with ID '{reminder_id}' not found."}
            
            if not reminder.is_recurring:
                return {"status": "error", "message": f"Reminder '{reminder_id}' is not a recurring reminder."}
            
            upcoming = self.reminder_manager.get_upcoming_occurrences(reminder_id, days_ahead)
            
            if not upcoming:
                return {"status": "success", "message": "No upcoming occurrences found.", "occurrences": []}
            
            formatted_occurrences = []
            for occurrence_utc in upcoming:
                local_occurrence = occurrence_utc.astimezone(datetime.datetime.now().astimezone().tzinfo)
                formatted_occurrences.append({
                    "date": local_occurrence.strftime('%Y-%m-%d'),
                    "time": local_occurrence.strftime('%I:%M:%S %p'),
                    "datetime": local_occurrence.strftime('%Y-%m-%d %I:%M:%S %p %Z'),
                    "weekday": local_occurrence.strftime('%A')
                })
            
            pattern_desc = self._format_recurrence_pattern(reminder.recurrence_pattern)
            
            return {
                "status": "success",
                "reminder_id": reminder_id,
                "reminder_text": reminder.reminder_text,
                "pattern": pattern_desc,
                "days_ahead": days_ahead,
                "occurrence_count": reminder.occurrence_count,
                "occurrences": formatted_occurrences
            }
            
        except Exception as e:
            logger.error(f"Error showing recurring schedule: {e}", exc_info=True)
            return {"status": "error", "message": f"Error showing schedule: {str(e)}"}

    def pause_recurring_reminder(self, reminder_id: str) -> Dict[str, Any]:
        """
        Pause a recurring reminder.
        
        Args:
            reminder_id: The unique ID of the recurring reminder
            
        Returns:
            Dictionary confirming the operation
        """
        try:
            success = self.reminder_manager.pause_recurring_reminder(reminder_id)
            if success:
                return {"status": "success", "message": f"Recurring reminder '{reminder_id}' has been paused."}
            else:
                return {"status": "error", "message": f"Failed to pause reminder '{reminder_id}'. It may not exist or may not be recurring."}
        except Exception as e:
            logger.error(f"Error pausing recurring reminder: {e}", exc_info=True)
            return {"status": "error", "message": f"Error pausing reminder: {str(e)}"}

    def resume_recurring_reminder(self, reminder_id: str) -> Dict[str, Any]:
        """
        Resume a paused recurring reminder.
        
        Args:
            reminder_id: The unique ID of the recurring reminder
            
        Returns:
            Dictionary confirming the operation
        """
        try:
            success = self.reminder_manager.resume_recurring_reminder(reminder_id)
            if success:
                return {"status": "success", "message": f"Recurring reminder '{reminder_id}' has been resumed."}
            else:
                return {"status": "error", "message": f"Failed to resume reminder '{reminder_id}'. It may not exist or may not be paused."}
        except Exception as e:
            logger.error(f"Error resuming recurring reminder: {e}", exc_info=True)
            return {"status": "error", "message": f"Error resuming reminder: {str(e)}"}

    def stop_recurring_reminder(self, reminder_id: str) -> Dict[str, Any]:
        """
        Stop a recurring reminder completely.
        
        Args:
            reminder_id: The unique ID of the recurring reminder
            
        Returns:
            Dictionary confirming the operation
        """
        try:
            success = self.reminder_manager.stop_recurring_reminder(reminder_id)
            if success:
                return {"status": "success", "message": f"Recurring reminder '{reminder_id}' has been stopped."}
            else:
                return {"status": "error", "message": f"Failed to stop reminder '{reminder_id}'. It may not exist or may not be recurring."}
        except Exception as e:
            logger.error(f"Error stopping recurring reminder: {e}", exc_info=True)
            return {"status": "error", "message": f"Error stopping reminder: {str(e)}"}

    def skip_next_occurrence(self, reminder_id: str) -> Dict[str, Any]:
        """
        Skip the next occurrence of a recurring reminder.
        
        Args:
            reminder_id: The unique ID of the recurring reminder
            
        Returns:
            Dictionary confirming the operation
        """
        try:
            success = self.reminder_manager.skip_next_occurrence(reminder_id)
            if success:
                return {"status": "success", "message": f"Next occurrence of recurring reminder '{reminder_id}' has been skipped."}
            else:
                return {"status": "error", "message": f"Failed to skip next occurrence for reminder '{reminder_id}'. It may not exist or may not be recurring."}
        except Exception as e:
            logger.error(f"Error skipping next occurrence: {e}", exc_info=True)
            return {"status": "error", "message": f"Error skipping occurrence: {str(e)}"}

    def _format_recurrence_pattern(self, pattern: Dict[str, Any]) -> str:
        """Format a recurrence pattern into a human-readable string"""
        if not pattern:
            return "Unknown pattern"
            
        recurrence_type = pattern.get("type", "unknown")
        interval = pattern.get("interval", 1)
        time_of_day = pattern.get("time_of_day", {})
        
        # Format time
        hour = time_of_day.get("hour", 9)
        minute = time_of_day.get("minute", 0)
        time_str = f"{hour:02d}:{minute:02d}"
        
        # Format pattern
        if recurrence_type == "daily":
            if interval == 1:
                base = "Daily"
            else:
                base = f"Every {interval} days"
            
            weekdays_only = pattern.get("advanced_options", {}).get("weekdays_only", False)
            if weekdays_only:
                base += " (weekdays only)"
                
        elif recurrence_type == "weekly":
            days_of_week = pattern.get("days_of_week", [])
            day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
            
            if interval == 1:
                if len(days_of_week) == 7:
                    base = "Daily"
                elif len(days_of_week) == 5 and set(days_of_week) == {0, 1, 2, 3, 4}:
                    base = "Weekdays"
                elif len(days_of_week) == 1:
                    base = f"Every {day_names[days_of_week[0]]}"
                else:
                    day_list = ", ".join([day_names[d] for d in sorted(days_of_week)])
                    base = f"Weekly on {day_list}"
            else:
                base = f"Every {interval} weeks"
                
        elif recurrence_type == "monthly":
            day_of_month = pattern.get("day_of_month", 1)
            if interval == 1:
                base = f"Monthly on day {day_of_month}"
            else:
                base = f"Every {interval} months on day {day_of_month}"
                
        elif recurrence_type == "yearly":
            month_of_year = pattern.get("month_of_year", 1)
            day_of_month = pattern.get("day_of_month", 1)
            month_names = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", 
                          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
            if interval == 1:
                base = f"Yearly on {month_names[month_of_year]} {day_of_month}"
            else:
                base = f"Every {interval} years on {month_names[month_of_year]} {day_of_month}"
        else:
            base = f"Unknown ({recurrence_type})"
        
        return f"{base} at {time_str}"

    def get_function_declarations(self) -> List[Dict[str, Any]]:
        """
        Returns a list of function declarations for the LLM.
        """
        return [
            {
                "name": "reminder_set_reminder",
                "description": "⚠️ LEGACY FUNCTION: Sets basic reminders without conflict detection. For scheduling events, meetings, or activities, use smart_notification_add_event instead. This function is only for simple reminders that don't need conflict checking (e.g., 'take medicine', 'water plants').",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "year": {"type": "INTEGER", "description": "The target year for the reminder (e.g., 2024)."},
                        "month": {"type": "INTEGER", "description": "The target month (1-12)."},
                        "day": {"type": "INTEGER", "description": "The target day of the month."},
                        "hour": {"type": "INTEGER", "description": "The target hour (0-23)."},
                        "minute": {"type": "INTEGER", "description": "The target minute (0-59)."},
                        "second": {"type": "INTEGER", "description": "The target second (0-59)."},
                        "reminder_text": {"type": "STRING", "description": "The text content of the reminder."}
                    },
                    "required": ["year", "month", "day", "hour", "minute", "second", "reminder_text"]
                }
            },
            {
                "name": "reminder_list_reminders",
                "description": "Lists reminders based on their status (e.g., pending, triggered, all).",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "status": {
                            "type": "STRING", 
                            "description": "Filter reminders by status: 'pending', 'triggered', 'acknowledged', 'cancelled', or 'all'. Defaults to 'pending'."
                        }
                    },
                    "required": []
                }
            },
            {
                "name": "reminder_cancel_reminder",
                "description": "Cancels a specific pending reminder by its unique ID.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "reminder_id": {"type": "STRING", "description": "The unique ID of the reminder to cancel."}
                    },
                    "required": ["reminder_id"]
                }
            },
            {
                "name": "reminder_get_reminder_details",
                "description": "Gets the full details of a specific reminder by its ID. Useful when the user wants to see the full text of a triggered reminder alert.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "reminder_id": {"type": "STRING", "description": "The unique ID of the reminder to get details for."}
                    },
                    "required": ["reminder_id"]
                }
            },
            {
                "name": "reminder_acknowledge_reminder",
                "description": "Acknowledges a triggered reminder, marking it as seen or dismissed by the user.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "reminder_id": {"type": "STRING", "description": "The unique ID of the triggered reminder to acknowledge."}
                    },
                    "required": ["reminder_id"]
                }
            },
            {
                "name": "reminder_delete_acknowledged_reminders",
                "description": "Deletes all reminders that have been previously acknowledged by the user. Useful for cleaning up old, completed reminders.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {},
                    "required": []
                }
            },
            {
                "name": "reminder_set_recurring_reminder",
                "description": "Sets a new recurring reminder with specified pattern. You MUST calculate the absolute start date and time based on the user's request. Use this for requests like 'remind me daily', 'every Monday', 'monthly on the 15th', etc.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "recurrence_type": {
                            "type": "STRING",
                            "enum": ["daily", "weekly", "monthly", "yearly"],
                            "description": "Type of recurrence pattern"
                        },
                        "reminder_text": {"type": "STRING", "description": "The text content of the reminder"},
                        "start_year": {"type": "INTEGER", "description": "Year to start the recurring reminder"},
                        "start_month": {"type": "INTEGER", "description": "Month to start (1-12)"},
                        "start_day": {"type": "INTEGER", "description": "Day to start"},
                        "time_hour": {"type": "INTEGER", "description": "Hour for the reminder (0-23)"},
                        "time_minute": {"type": "INTEGER", "description": "Minute for the reminder (0-59)"},
                                                 "time_second": {"type": "INTEGER", "description": "Second for the reminder (0-59)"},
                         "interval": {"type": "INTEGER", "description": "Interval between occurrences (e.g., 2 for every 2 weeks)"},
                        "days_of_week": {
                            "type": "ARRAY",
                            "items": {"type": "INTEGER"},
                            "description": "For weekly reminders - list of weekday numbers (0=Monday, 6=Sunday)"
                        },
                                                 "end_condition_type": {
                             "type": "STRING",
                             "enum": ["never", "until_date", "after_count"],
                             "description": "How the recurrence should end"
                         },
                         "end_date_year": {"type": "INTEGER", "description": "End year (required if end_condition_type is 'until_date')"},
                         "end_date_month": {"type": "INTEGER", "description": "End month (required if end_condition_type is 'until_date')"},
                         "end_date_day": {"type": "INTEGER", "description": "End day (required if end_condition_type is 'until_date')"},
                         "max_occurrences": {"type": "INTEGER", "description": "Max number of occurrences (required if end_condition_type is 'after_count')"},
                         "weekdays_only": {"type": "BOOLEAN", "description": "Skip weekends for daily reminders"},
                         "skip_holidays": {"type": "BOOLEAN", "description": "Skip holidays"}
                    },
                    "required": ["recurrence_type", "reminder_text", "start_year", "start_month", "start_day", "time_hour", "time_minute"]
                }
            },
            {
                "name": "reminder_list_recurring_reminders",
                "description": "Lists recurring reminders based on their status.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                                                 "status": {
                             "type": "STRING",
                             "enum": ["active", "paused", "completed", "all"],
                             "description": "Filter recurring reminders by status"
                         }
                    },
                    "required": []
                }
            },
            {
                "name": "reminder_show_recurring_schedule",
                "description": "Shows upcoming occurrences for a recurring reminder.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "reminder_id": {"type": "STRING", "description": "The unique ID of the recurring reminder"},
                                                 "days_ahead": {"type": "INTEGER", "description": "Number of days to look ahead"}
                    },
                    "required": ["reminder_id"]
                }
            },
            {
                "name": "reminder_pause_recurring_reminder",
                "description": "Pauses a recurring reminder temporarily.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "reminder_id": {"type": "STRING", "description": "The unique ID of the recurring reminder to pause"}
                    },
                    "required": ["reminder_id"]
                }
            },
            {
                "name": "reminder_resume_recurring_reminder",
                "description": "Resumes a paused recurring reminder.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "reminder_id": {"type": "STRING", "description": "The unique ID of the recurring reminder to resume"}
                    },
                    "required": ["reminder_id"]
                }
            },
            {
                "name": "reminder_stop_recurring_reminder",
                "description": "Stops a recurring reminder completely (no more occurrences will be generated).",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "reminder_id": {"type": "STRING", "description": "The unique ID of the recurring reminder to stop"}
                    },
                    "required": ["reminder_id"]
                }
            },
            {
                "name": "reminder_skip_next_occurrence",
                "description": "Skips the next occurrence of a recurring reminder.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "reminder_id": {"type": "STRING", "description": "The unique ID of the recurring reminder"}
                    },
                    "required": ["reminder_id"]
                }
            }
        ] 