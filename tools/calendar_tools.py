"""
AgentBlack Calendar Tools — LLM Tool Bus Interface
====================================================
All 15 calendar tools callable by the agent via the Tool Bus.

The agent MUST plan before calling any calendar tool:
  1. Classify event type + importance
  2. Identify people involved
  3. Check for conflicts
  4. Let AIE handle alert chain generation automatically
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

logger = logging.getLogger("agent_black.tools.calendar")


class CalendarTools:
    """LLM-callable calendar tool wrappers registered on the AgentBlack Tool Bus."""

    def __init__(self, config: Dict[str, Any], calendar_manager: Any) -> None:
        self.config = config
        self.cm = calendar_manager
        logger.info("CalendarTools initialised")

    # ── 1. Add event ─────────────────────────────────────────────────────────

    def calendar_add_event(
        self,
        title: str,
        category: str,
        importance: str,
        start_year: int,
        start_month: int,
        start_day: int,
        start_hour: int = 0,
        start_minute: int = 0,
        end_year: Optional[int] = None,
        end_month: Optional[int] = None,
        end_day: Optional[int] = None,
        end_hour: Optional[int] = None,
        end_minute: Optional[int] = None,
        is_all_day: bool = False,
        location: str = "",
        description: str = "",
        people: Optional[List[str]] = None,
        recurrence_freq: Optional[str] = None,
        recurrence_interval: int = 1,
        recurrence_end_type: str = "never",
        recurrence_max_occurrences: Optional[int] = None,
        recurrence_until_date: Optional[str] = None,
        custom_alert_specs: Optional[List[Dict]] = None,
    ) -> Dict[str, Any]:
        """Add a new calendar event with automatic smart alert scheduling."""
        try:
            start_dt = datetime(int(start_year), int(start_month), int(start_day),
                                int(start_hour), int(start_minute))

            end_dt = None
            if all(v is not None for v in [end_year, end_month, end_day]):
                end_dt = datetime(int(end_year), int(end_month), int(end_day),
                                  int(end_hour or start_hour), int(end_minute or start_minute))

            recurrence = None
            if recurrence_freq:
                recurrence = {
                    "freq": recurrence_freq,
                    "interval": int(recurrence_interval),
                    "end_type": recurrence_end_type,
                    "max_occurrences": recurrence_max_occurrences,
                    "until_date": recurrence_until_date,
                }

            return self.cm.add_event(
                title=title,
                category=category,
                importance=importance,
                start_datetime=start_dt,
                end_datetime=end_dt,
                is_all_day=is_all_day,
                location=location,
                description=description,
                people=people or [],
                recurrence_rule=recurrence,
                custom_alerts=custom_alert_specs,
            )
        except Exception as e:
            logger.error("calendar_add_event error: %s", e, exc_info=True)
            return {"success": False, "error": str(e)}

    # ── 2. Add birthday (shortcut) ────────────────────────────────────────────

    def calendar_add_birthday(
        self,
        name: str,
        birth_month: int,
        birth_day: int,
        importance: str = "normal",
    ) -> Dict[str, Any]:
        """
        Add a birthday event with automatic yearly recurrence.
        importance='high' or 'critical' = important birthday (3 alerts).
        importance='normal' or 'low'    = normal birthday (1 alert night before).
        ALWAYS ask the user whether this is an important or normal birthday if not obvious.
        """
        try:
            return self.cm.add_birthday(
                name=name,
                birth_month=int(birth_month),
                birth_day=int(birth_day),
                importance=importance,
            )
        except Exception as e:
            logger.error("calendar_add_birthday error: %s", e, exc_info=True)
            return {"success": False, "error": str(e)}

    # ── 3. Update event ───────────────────────────────────────────────────────

    def calendar_update_event(
        self,
        event_id: str,
        title: Optional[str] = None,
        category: Optional[str] = None,
        importance: Optional[str] = None,
        start_year: Optional[int] = None,
        start_month: Optional[int] = None,
        start_day: Optional[int] = None,
        start_hour: Optional[int] = None,
        start_minute: Optional[int] = None,
        end_year: Optional[int] = None,
        end_month: Optional[int] = None,
        end_day: Optional[int] = None,
        end_hour: Optional[int] = None,
        end_minute: Optional[int] = None,
        location: Optional[str] = None,
        description: Optional[str] = None,
        people: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Update an event. For recurring events, the agent MUST ask the user
        before calling this: 'Update just this occurrence, this + future, or all?'
        No default — always ask.
        """
        try:
            updates: Dict[str, Any] = {}
            if title is not None:
                updates["title"] = title
            if category is not None:
                updates["category"] = category.lower()
            if importance is not None:
                updates["importance"] = importance.lower()
            if people is not None:
                updates["people"] = people
            if location is not None:
                updates["location"] = location
            if description is not None:
                updates["description"] = description

            if all(v is not None for v in [start_year, start_month, start_day]):
                h = start_hour or 0
                m = start_minute or 0
                updates["start_datetime"] = datetime(
                    int(start_year), int(start_month), int(start_day), int(h), int(m)
                ).isoformat()

            if all(v is not None for v in [end_year, end_month, end_day]):
                h = end_hour or 0
                m = end_minute or 0
                updates["end_datetime"] = datetime(
                    int(end_year), int(end_month), int(end_day), int(h), int(m)
                ).isoformat()

            return self.cm.update_event(event_id, **updates)
        except Exception as e:
            logger.error("calendar_update_event error: %s", e, exc_info=True)
            return {"success": False, "error": str(e)}

    # ── 4. Delete event ───────────────────────────────────────────────────────

    def calendar_delete_event(self, event_id: str) -> Dict[str, Any]:
        """Delete (cancel) a calendar event and remove its pending alerts."""
        try:
            return self.cm.delete_event(event_id)
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ── 5. Get event details ──────────────────────────────────────────────────

    def calendar_get_event(self, event_id: str) -> Dict[str, Any]:
        """Get full details for a specific calendar event including its alert chain."""
        try:
            result = self.cm.get_event(event_id)
            if result is None:
                return {"success": False, "error": f"Event {event_id!r} not found"}
            return {"success": True, "event": result}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ── 6. List events ────────────────────────────────────────────────────────

    def calendar_list_events(
        self,
        start_year: Optional[int] = None,
        start_month: Optional[int] = None,
        start_day: Optional[int] = None,
        end_year: Optional[int] = None,
        end_month: Optional[int] = None,
        end_day: Optional[int] = None,
        category: Optional[str] = None,
        importance: Optional[str] = None,
        limit: int = 30,
    ) -> Dict[str, Any]:
        """List events filtered by date range, category, or importance."""
        try:
            start_d = (
                date(int(start_year), int(start_month), int(start_day))
                if all(v is not None for v in [start_year, start_month, start_day])
                else None
            )
            end_d = (
                date(int(end_year), int(end_month), int(end_day))
                if all(v is not None for v in [end_year, end_month, end_day])
                else None
            )
            events = self.cm.list_events(
                start_date=start_d, end_date=end_d,
                category=category, importance=importance, limit=int(limit),
            )
            return {"success": True, "events": events, "count": len(events)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ── 7. Search events ──────────────────────────────────────────────────────

    def calendar_search_events(self, query: str) -> Dict[str, Any]:
        """Full-text search across event titles, descriptions, people, and locations."""
        try:
            results = self.cm.search_events(query)
            return {"success": True, "results": results, "count": len(results)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ── 8. Day view ───────────────────────────────────────────────────────────

    def calendar_view_day(
        self, year: int, month: int, day: int
    ) -> Dict[str, Any]:
        """Get all events for a specific day (like Google Calendar Day view)."""
        try:
            result = self.cm.view_day(date(int(year), int(month), int(day)))
            return {"success": True, **result}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ── 9. Week view ──────────────────────────────────────────────────────────

    def calendar_view_week(
        self, year: int, month: int, day: int
    ) -> Dict[str, Any]:
        """Get all events for the week containing the given date."""
        try:
            result = self.cm.view_week(date(int(year), int(month), int(day)))
            return {"success": True, **result}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ── 10. Month view ────────────────────────────────────────────────────────

    def calendar_view_month(self, year: int, month: int) -> Dict[str, Any]:
        """Get a summary of all events in a given month."""
        try:
            result = self.cm.view_month(int(year), int(month))
            return {"success": True, **result}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ── 11. Agenda ────────────────────────────────────────────────────────────

    def calendar_get_agenda(self, days_ahead: int = 7) -> Dict[str, Any]:
        """
        Get the agenda view: today + next N days grouped by date.
        Use this for morning briefings or 'what's my week look like?' requests.
        """
        try:
            result = self.cm.get_agenda(int(days_ahead))
            return {"success": True, **result}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ── 12. Upcoming events ───────────────────────────────────────────────────

    def calendar_get_upcoming(self, limit: int = 5) -> Dict[str, Any]:
        """Get the next N upcoming events from right now."""
        try:
            events = self.cm.get_upcoming(int(limit))
            return {"success": True, "upcoming": events, "count": len(events)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ── 13. Conflict check ────────────────────────────────────────────────────

    def calendar_check_conflicts(
        self,
        start_year: int, start_month: int, start_day: int,
        start_hour: int, start_minute: int,
        end_year: int, end_month: int, end_day: int,
        end_hour: int, end_minute: int,
        exclude_event_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Check if a proposed time slot conflicts with any existing events."""
        try:
            start = datetime(int(start_year), int(start_month), int(start_day),
                             int(start_hour), int(start_minute))
            end = datetime(int(end_year), int(end_month), int(end_day),
                           int(end_hour), int(end_minute))
            conflicts = self.cm.check_conflicts(start, end, exclude_id=exclude_event_id)
            return {
                "success": True,
                "has_conflicts": len(conflicts) > 0,
                "conflicts": conflicts,
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ── 14. Snooze alert ──────────────────────────────────────────────────────

    def calendar_snooze_alert(
        self, alert_id: str, snooze_minutes: int
    ) -> Dict[str, Any]:
        """
        Snooze a calendar alert for N minutes.
        The agent calls this AFTER asking the user how long to snooze.
        Never use a default — always ask the user first.
        """
        try:
            return self.cm.snooze_alert(alert_id, int(snooze_minutes))
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ── 15. Dismiss alert ─────────────────────────────────────────────────────

    def calendar_dismiss_alert(self, alert_id: str) -> Dict[str, Any]:
        """Dismiss a calendar alert (mark as dismissed, no further firing)."""
        try:
            return self.cm.dismiss_alert(alert_id)
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ── 16. List pending alerts (agent self-check) ────────────────────────────

    def calendar_list_pending_alerts(self, hours_ahead: int = 24) -> Dict[str, Any]:
        """
        List all alerts scheduled to fire in the next N hours.
        Use this to proactively brief the user about upcoming reminders.
        """
        try:
            alerts = self.cm.list_pending_alerts(int(hours_ahead))
            return {"success": True, "alerts": alerts, "count": len(alerts)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ─────────────────────────────────────────────────────────────────────────
    # Tool declarations for LLM
    # ─────────────────────────────────────────────────────────────────────────

    def get_function_declarations(self) -> List[Dict[str, Any]]:  # noqa: C901
        return [
            {
                "name": "calendar_add_event",
                "description": (
                    "Add a new calendar event with automatic smart alert scheduling via the AIE. "
                    "BEFORE calling: classify category + importance. "
                    "Categories: birthday/meeting/deadline/travel/health/personal/social/holiday/workout/work. "
                    "Importance: critical/high/normal/low. "
                    "The alert chain is auto-generated — only set custom_alert_specs if the user explicitly requested specific times."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "title": {"type": "STRING", "description": "Event title"},
                        "category": {"type": "STRING", "description": "Event category: birthday/meeting/deadline/travel/health/personal/social/holiday/workout/work"},
                        "importance": {"type": "STRING", "description": "Importance level: critical/high/normal/low"},
                        "start_year": {"type": "INTEGER"},
                        "start_month": {"type": "INTEGER"},
                        "start_day": {"type": "INTEGER"},
                        "start_hour": {"type": "INTEGER", "description": "24-hour format (0-23). Use 0 for all-day events."},
                        "start_minute": {"type": "INTEGER"},
                        "end_year": {"type": "INTEGER"},
                        "end_month": {"type": "INTEGER"},
                        "end_day": {"type": "INTEGER"},
                        "end_hour": {"type": "INTEGER"},
                        "end_minute": {"type": "INTEGER"},
                        "is_all_day": {"type": "BOOLEAN", "description": "True for all-day events like birthdays, holidays"},
                        "location": {"type": "STRING"},
                        "description": {"type": "STRING"},
                        "people": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "List of people involved"},
                        "recurrence_freq": {"type": "STRING", "description": "daily/weekly/monthly/yearly — only if recurring"},
                        "recurrence_interval": {"type": "INTEGER", "description": "Every N freq units (default 1)"},
                        "recurrence_end_type": {"type": "STRING", "description": "never/until_date/after_count"},
                        "recurrence_max_occurrences": {"type": "INTEGER"},
                        "recurrence_until_date": {"type": "STRING", "description": "ISO date YYYY-MM-DD"},
                        "custom_alert_specs": {
                            "type": "ARRAY",
                            "description": "Custom alert specs — only if user explicitly requested specific alert times",
                            "items": {
                                "type": "OBJECT",
                                "properties": {
                                    "offset_days": {"type": "INTEGER", "description": "Days relative to event date (negative = before)"},
                                    "time": {"type": "STRING", "description": "HH:MM for offset_days alerts"},
                                    "offset_hours": {"type": "NUMBER", "description": "Hours before event (negative)"},
                                    "offset_minutes": {"type": "NUMBER"},
                                    "message": {"type": "STRING"},
                                    "priority": {"type": "STRING"},
                                }
                            }
                        },
                    },
                    "required": ["title", "category", "importance", "start_year", "start_month", "start_day"],
                },
            },
            {
                "name": "calendar_add_birthday",
                "description": (
                    "Add a birthday event with automatic yearly recurrence and smart alert chain. "
                    "IMPORTANT: Always ask the user whether this is an important or normal birthday if not obvious from context. "
                    "Important = family / very close friends / partner. Normal = acquaintances / colleagues / distant friends. "
                    "Important birthdays get 3 alerts; normal birthdays get 1."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "name": {"type": "STRING", "description": "Person's name"},
                        "birth_month": {"type": "INTEGER", "description": "Month 1-12"},
                        "birth_day": {"type": "INTEGER", "description": "Day 1-31"},
                        "importance": {"type": "STRING", "description": "high (important birthday) or normal (casual birthday)"},
                    },
                    "required": ["name", "birth_month", "birth_day", "importance"],
                },
            },
            {
                "name": "calendar_update_event",
                "description": (
                    "Update a calendar event. "
                    "CRITICAL: For recurring events, ALWAYS ask the user first: "
                    "'Would you like to change just this occurrence, this and all future events, or all occurrences?' "
                    "Never assume a default — wait for the user's answer."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "event_id": {"type": "STRING"},
                        "title": {"type": "STRING"},
                        "category": {"type": "STRING"},
                        "importance": {"type": "STRING"},
                        "start_year": {"type": "INTEGER"},
                        "start_month": {"type": "INTEGER"},
                        "start_day": {"type": "INTEGER"},
                        "start_hour": {"type": "INTEGER"},
                        "start_minute": {"type": "INTEGER"},
                        "end_year": {"type": "INTEGER"},
                        "end_month": {"type": "INTEGER"},
                        "end_day": {"type": "INTEGER"},
                        "end_hour": {"type": "INTEGER"},
                        "end_minute": {"type": "INTEGER"},
                        "location": {"type": "STRING"},
                        "description": {"type": "STRING"},
                        "people": {"type": "ARRAY", "items": {"type": "STRING"}},
                    },
                    "required": ["event_id"],
                },
            },
            {
                "name": "calendar_delete_event",
                "description": "Cancel and remove a calendar event and its pending alerts.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {"event_id": {"type": "STRING"}},
                    "required": ["event_id"],
                },
            },
            {
                "name": "calendar_get_event",
                "description": "Get full details of a specific calendar event including its alert chain.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {"event_id": {"type": "STRING"}},
                    "required": ["event_id"],
                },
            },
            {
                "name": "calendar_list_events",
                "description": "List calendar events filtered by date range, category, or importance.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "start_year": {"type": "INTEGER"},
                        "start_month": {"type": "INTEGER"},
                        "start_day": {"type": "INTEGER"},
                        "end_year": {"type": "INTEGER"},
                        "end_month": {"type": "INTEGER"},
                        "end_day": {"type": "INTEGER"},
                        "category": {"type": "STRING"},
                        "importance": {"type": "STRING"},
                        "limit": {"type": "INTEGER", "description": "Max results (default 30)"},
                    },
                    "required": [],
                },
            },
            {
                "name": "calendar_search_events",
                "description": "Full-text search across event titles, descriptions, people, and locations.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {"query": {"type": "STRING"}},
                    "required": ["query"],
                },
            },
            {
                "name": "calendar_view_day",
                "description": "Get all events for a specific day (Google Calendar Day view).",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "year": {"type": "INTEGER"},
                        "month": {"type": "INTEGER"},
                        "day": {"type": "INTEGER"},
                    },
                    "required": ["year", "month", "day"],
                },
            },
            {
                "name": "calendar_view_week",
                "description": "Get all events for the week containing the given date.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "year": {"type": "INTEGER"},
                        "month": {"type": "INTEGER"},
                        "day": {"type": "INTEGER"},
                    },
                    "required": ["year", "month", "day"],
                },
            },
            {
                "name": "calendar_view_month",
                "description": "Get a summary of all events in a given month.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "year": {"type": "INTEGER"},
                        "month": {"type": "INTEGER"},
                    },
                    "required": ["year", "month"],
                },
            },
            {
                "name": "calendar_get_agenda",
                "description": (
                    "Get the agenda view: today + next N days grouped by date. "
                    "Use this for morning briefings or 'what's my week look like?' requests."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "days_ahead": {"type": "INTEGER", "description": "Number of days to look ahead (default 7)"},
                    },
                    "required": [],
                },
            },
            {
                "name": "calendar_get_upcoming",
                "description": "Get the next N upcoming events from right now.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "limit": {"type": "INTEGER", "description": "Number of events to return (default 5)"},
                    },
                    "required": [],
                },
            },
            {
                "name": "calendar_check_conflicts",
                "description": "Check if a proposed time slot conflicts with any existing calendar events.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "start_year": {"type": "INTEGER"},
                        "start_month": {"type": "INTEGER"},
                        "start_day": {"type": "INTEGER"},
                        "start_hour": {"type": "INTEGER"},
                        "start_minute": {"type": "INTEGER"},
                        "end_year": {"type": "INTEGER"},
                        "end_month": {"type": "INTEGER"},
                        "end_day": {"type": "INTEGER"},
                        "end_hour": {"type": "INTEGER"},
                        "end_minute": {"type": "INTEGER"},
                        "exclude_event_id": {"type": "STRING", "description": "Event ID to exclude (when editing)"},
                    },
                    "required": ["start_year", "start_month", "start_day", "start_hour", "start_minute",
                                 "end_year", "end_month", "end_day", "end_hour", "end_minute"],
                },
            },
            {
                "name": "calendar_snooze_alert",
                "description": (
                    "Snooze a calendar alert for N minutes. "
                    "ALWAYS ask the user how long to snooze BEFORE calling this — never use a default. "
                    "Example: 'How long would you like to snooze this? (10 min, 30 min, 1 hour...)'"
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "alert_id": {"type": "STRING"},
                        "snooze_minutes": {"type": "INTEGER", "description": "Minutes to snooze (user-specified)"},
                    },
                    "required": ["alert_id", "snooze_minutes"],
                },
            },
            {
                "name": "calendar_dismiss_alert",
                "description": "Dismiss a calendar alert (user chose not to act on it).",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {"alert_id": {"type": "STRING"}},
                    "required": ["alert_id"],
                },
            },
            {
                "name": "calendar_list_pending_alerts",
                "description": (
                    "List all calendar alerts scheduled to fire in the next N hours. "
                    "Use this to proactively inform the user about upcoming reminders."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "hours_ahead": {"type": "INTEGER", "description": "Look-ahead window in hours (default 24)"},
                    },
                    "required": [],
                },
            },
        ]
