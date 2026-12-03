"""
Recurrence Calculator - Handles calculation of recurring reminder patterns
"""
import datetime
import logging
from typing import Dict, List, Any, Optional, Tuple
from dateutil.relativedelta import relativedelta
import calendar

logger = logging.getLogger("agent_black.managers.recurrence_calculator")

class RecurrenceCalculator:
    """Handles calculation of next occurrence times for recurring reminders"""
    
    def __init__(self):
        self.holidays = set()  # Can be enhanced with holiday detection
        logger.info("RecurrenceCalculator initialized")
    
    def calculate_next_occurrence(self, reminder, from_datetime: Optional[datetime.datetime] = None) -> Optional[datetime.datetime]:
        """
        Calculate the next occurrence after the given datetime
        
        Args:
            reminder: Reminder object with recurrence pattern
            from_datetime: Calculate from this time (default: now)
            
        Returns:
            Next occurrence datetime or None if no more occurrences
        """
        if not reminder.is_recurring or not reminder.recurrence_pattern:
            return None
            
        if from_datetime is None:
            from_datetime = datetime.datetime.now(datetime.timezone.utc)
            
        pattern = reminder.recurrence_pattern
        recurrence_type = pattern.get("type", "daily")
        interval = pattern.get("interval", 1)
        
        # Check if we've reached max occurrences
        if reminder.max_occurrences and reminder.occurrence_count >= reminder.max_occurrences:
            return None
            
        # Check if we've passed the end date
        if reminder.end_date_utc and from_datetime >= reminder.end_date_utc:
            return None
            
        try:
            if recurrence_type == "daily":
                return self._calculate_daily_occurrence(reminder, pattern, from_datetime, interval)
            elif recurrence_type == "weekly":
                return self._calculate_weekly_occurrence(reminder, pattern, from_datetime, interval)
            elif recurrence_type == "monthly":
                return self._calculate_monthly_occurrence(reminder, pattern, from_datetime, interval)
            elif recurrence_type == "yearly":
                return self._calculate_yearly_occurrence(reminder, pattern, from_datetime, interval)
            elif recurrence_type == "custom":
                return self._calculate_custom_occurrence(reminder, pattern, from_datetime)
            else:
                logger.error(f"Unknown recurrence type: {recurrence_type}")
                return None
                
        except Exception as e:
            logger.error(f"Error calculating next occurrence: {e}", exc_info=True)
            return None
    
    def _calculate_daily_occurrence(self, reminder, pattern: Dict, from_datetime: datetime.datetime, interval: int) -> Optional[datetime.datetime]:
        """Calculate next daily occurrence"""
        target_time = pattern.get("time_of_day", {"hour": 7, "minute": 0, "second": 0})
        weekdays_only = pattern.get("advanced_options", {}).get("weekdays_only", False)
        
        # Start from the next day
        next_date = from_datetime.date() + datetime.timedelta(days=1)
        
        while True:
            # Create target datetime
            target_dt = datetime.datetime.combine(
                next_date, 
                datetime.time(target_time["hour"], target_time["minute"], target_time["second"])
            )
            target_dt = target_dt.replace(tzinfo=from_datetime.tzinfo)
            
            # Check if this date is valid
            if not weekdays_only or next_date.weekday() < 5:  # 0-4 are Mon-Fri
                if not self._is_skipped_date(reminder, target_dt):
                    return target_dt
            
            # Move to next interval
            next_date += datetime.timedelta(days=interval)
            
            # Safety check to prevent infinite loops
            if (target_dt - from_datetime).days > 365 * 2:  # 2 years max
                logger.warning("Daily recurrence calculation exceeded safety limit")
                return None
    
    def _calculate_weekly_occurrence(self, reminder, pattern: Dict, from_datetime: datetime.datetime, interval: int) -> Optional[datetime.datetime]:
        """Calculate next weekly occurrence"""
        target_time = pattern.get("time_of_day", {"hour": 7, "minute": 0, "second": 0})
        days_of_week = pattern.get("days_of_week", [from_datetime.weekday()])
        
        # Start from tomorrow
        current_date = from_datetime.date() + datetime.timedelta(days=1)
        
        for _ in range(366):  # Safety limit: check for 1 year
            # Check if current day is in our target days
            if current_date.weekday() in days_of_week:
                target_dt = datetime.datetime.combine(
                    current_date,
                    datetime.time(target_time["hour"], target_time["minute"], target_time["second"])
                )
                target_dt = target_dt.replace(tzinfo=from_datetime.tzinfo)
                
                if not self._is_skipped_date(reminder, target_dt):
                    return target_dt
            
            current_date += datetime.timedelta(days=1)
        
        logger.warning("Weekly recurrence calculation exceeded safety limit")
        return None
    
    def _calculate_monthly_occurrence(self, reminder, pattern: Dict, from_datetime: datetime.datetime, interval: int) -> Optional[datetime.datetime]:
        """Calculate next monthly occurrence"""
        target_time = pattern.get("time_of_day", {"hour": 7, "minute": 0, "second": 0})
        day_of_month = pattern.get("day_of_month", from_datetime.day)
        advanced_options = pattern.get("advanced_options", {})
        
        # Start from next month
        next_month_start = (from_datetime.replace(day=1) + relativedelta(months=1))
        
        for i in range(24):  # Check up to 2 years
            try:
                target_month = next_month_start + relativedelta(months=i * interval)
                
                # Handle special cases
                if advanced_options.get("last_day_of_month", False):
                    # Last day of the month
                    last_day = calendar.monthrange(target_month.year, target_month.month)[1]
                    target_day = last_day
                elif "nth_weekday" in advanced_options:
                    # e.g., "2nd Tuesday of the month"
                    nth_weekday = advanced_options["nth_weekday"]
                    target_day = self._get_nth_weekday(target_month.year, target_month.month, 
                                                     nth_weekday["week"], nth_weekday["day"])
                    if target_day is None:
                        continue
                else:
                    # Regular day of month
                    target_day = min(day_of_month, calendar.monthrange(target_month.year, target_month.month)[1])
                
                target_dt = datetime.datetime(
                    target_month.year, target_month.month, target_day,
                    target_time["hour"], target_time["minute"], target_time["second"],
                    tzinfo=from_datetime.tzinfo
                )
                
                if target_dt > from_datetime and not self._is_skipped_date(reminder, target_dt):
                    return target_dt
                    
            except (ValueError, OverflowError) as e:
                logger.warning(f"Error calculating monthly occurrence: {e}")
                continue
        
        logger.warning("Monthly recurrence calculation exceeded safety limit")
        return None
    
    def _calculate_yearly_occurrence(self, reminder, pattern: Dict, from_datetime: datetime.datetime, interval: int) -> Optional[datetime.datetime]:
        """Calculate next yearly occurrence"""
        target_time = pattern.get("time_of_day", {"hour": 7, "minute": 0, "second": 0})
        month_of_year = pattern.get("month_of_year", from_datetime.month)
        day_of_month = pattern.get("day_of_month", from_datetime.day)
        
        # Start from next year if we've passed this year's occurrence
        next_year = from_datetime.year
        if (from_datetime.month > month_of_year or 
            (from_datetime.month == month_of_year and from_datetime.day >= day_of_month)):
            next_year += 1
        
        for i in range(10):  # Check up to 10 years
            try:
                target_year = next_year + (i * interval)
                
                # Handle leap year for Feb 29
                if month_of_year == 2 and day_of_month == 29:
                    if not calendar.isleap(target_year):
                        day_of_month = 28
                
                target_dt = datetime.datetime(
                    target_year, month_of_year, day_of_month,
                    target_time["hour"], target_time["minute"], target_time["second"],
                    tzinfo=from_datetime.tzinfo
                )
                
                if not self._is_skipped_date(reminder, target_dt):
                    return target_dt
                    
            except (ValueError, OverflowError) as e:
                logger.warning(f"Error calculating yearly occurrence: {e}")
                continue
        
        logger.warning("Yearly recurrence calculation exceeded safety limit")
        return None
    
    def _calculate_custom_occurrence(self, reminder, pattern: Dict, from_datetime: datetime.datetime) -> Optional[datetime.datetime]:
        """Calculate custom recurrence patterns"""
        # This can be extended for complex custom patterns
        logger.warning("Custom recurrence patterns not yet implemented")
        return None
    
    def _get_nth_weekday(self, year: int, month: int, week: int, weekday: int) -> Optional[int]:
        """
        Get the nth occurrence of a weekday in a month
        e.g., 2nd Tuesday (week=2, weekday=1 where 0=Monday)
        """
        try:
            first_day = datetime.date(year, month, 1)
            first_weekday = first_day.weekday()
            
            # Calculate the first occurrence of the target weekday
            days_to_add = (weekday - first_weekday) % 7
            first_occurrence = 1 + days_to_add
            
            # Calculate the nth occurrence
            target_day = first_occurrence + (week - 1) * 7
            
            # Check if the day exists in this month
            last_day = calendar.monthrange(year, month)[1]
            if target_day <= last_day:
                return target_day
            else:
                return None
                
        except Exception as e:
            logger.error(f"Error calculating nth weekday: {e}")
            return None
    
    def _is_skipped_date(self, reminder, target_dt: datetime.datetime) -> bool:
        """Check if a date should be skipped"""
        # Check if date is in skipped occurrences
        if hasattr(reminder, 'skipped_occurrences') and reminder.skipped_occurrences:
            target_date_str = target_dt.date().isoformat()
            if target_date_str in reminder.skipped_occurrences:
                return True
        
        # Check for holidays if skip_holidays is enabled
        pattern = reminder.recurrence_pattern
        if pattern.get("advanced_options", {}).get("skip_holidays", False):
            if target_dt.date() in self.holidays:
                return True
        
        return False
    
    def calculate_all_occurrences(self, reminder, start_date: datetime.datetime, end_date: datetime.datetime) -> List[datetime.datetime]:
        """Generate all occurrences in a date range"""
        occurrences = []
        current_time = start_date
        
        # Safety limit
        max_occurrences = 1000
        count = 0
        
        while current_time < end_date and count < max_occurrences:
            next_occurrence = self.calculate_next_occurrence(reminder, current_time)
            if next_occurrence is None or next_occurrence > end_date:
                break
                
            occurrences.append(next_occurrence)
            current_time = next_occurrence + datetime.timedelta(seconds=1)
            count += 1
        
        return occurrences
    
    def skip_occurrence(self, reminder, skip_date: datetime.datetime) -> bool:
        """Mark a specific occurrence as skipped"""
        try:
            if not hasattr(reminder, 'skipped_occurrences'):
                reminder.skipped_occurrences = []
            
            skip_date_str = skip_date.date().isoformat()
            if skip_date_str not in reminder.skipped_occurrences:
                reminder.skipped_occurrences.append(skip_date_str)
                logger.info(f"Skipped occurrence on {skip_date_str} for reminder {reminder.id}")
                return True
            return False
            
        except Exception as e:
            logger.error(f"Error skipping occurrence: {e}")
            return False
    
    def is_occurrence_date(self, reminder, check_date: datetime.datetime) -> bool:
        """Check if a specific date matches the recurrence pattern"""
        if not reminder.is_recurring:
            return False
            
        # Get the pattern
        pattern = reminder.recurrence_pattern
        if not pattern:
            return False
            
        recurrence_type = pattern.get("type", "daily")
        target_time = pattern.get("time_of_day", {"hour": 7, "minute": 0, "second": 0})
        
        # Check if time matches
        if (check_date.hour != target_time["hour"] or 
            check_date.minute != target_time["minute"] or
            check_date.second != target_time["second"]):
            return False
        
        # Check pattern-specific rules
        if recurrence_type == "daily":
            weekdays_only = pattern.get("advanced_options", {}).get("weekdays_only", False)
            if weekdays_only and check_date.weekday() >= 5:  # Weekend
                return False
            return True
            
        elif recurrence_type == "weekly":
            days_of_week = pattern.get("days_of_week", [])
            return check_date.weekday() in days_of_week
            
        elif recurrence_type == "monthly":
            day_of_month = pattern.get("day_of_month", 1)
            return check_date.day == day_of_month
            
        elif recurrence_type == "yearly":
            month_of_year = pattern.get("month_of_year", 1)
            day_of_month = pattern.get("day_of_month", 1)
            return check_date.month == month_of_year and check_date.day == day_of_month
            
        return False

logger.info("RecurrenceCalculator class defined.") 