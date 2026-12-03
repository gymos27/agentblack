"""
Alert Intelligence Engine (AIE) — AgentBlack Calendar
======================================================
Decides WHEN and HOW MANY alerts to generate per calendar event.
Rules are deterministic and based on event category + importance level.

Birthday Rules (CONFIRMED):
  IMPORTANT (high/critical):
    - Day BEFORE at 09:00 AM  → plan ahead
    - Day OF    at 09:00 AM  → morning reminder
    - Day OF    at 09:00 PM  → evening follow-up
  NORMAL (normal/low):
    - Day BEFORE at 09:00 PM  → single heads-up the night before
"""

import logging
from datetime import datetime, timedelta, time as dt_time
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field

logger = logging.getLogger("agent_black.managers.alert_intelligence")


@dataclass
class ScheduledAlert:
    """A single alert in an event's alert chain."""
    alert_type: str       # day_before_morning / day_of_morning / day_of_evening / 15min_before / etc.
    fire_at: datetime     # Exact local datetime to fire this alert
    message: str          # The full notification message
    priority: str         # critical / high / normal / low


class AlertIntelligenceEngine:
    """
    Rule-based engine that generates smart alert chains for calendar events.

    Core philosophy: the agent never blindly sets one reminder.
    For each event it generates a contextually appropriate CHAIN of alerts,
    like a real personal assistant would.
    """

    def generate_alert_chain(
        self,
        event_id: str,
        title: str,
        category: str,
        importance: str,
        start_datetime: datetime,
        is_all_day: bool = False,
        people: Optional[List[str]] = None,
        custom_alerts: Optional[List[Dict]] = None,
    ) -> List[ScheduledAlert]:
        """
        Generate the full alert chain for a calendar event.

        If custom_alerts is provided (agent or user explicitly set times),
        those take precedence over the default rules.
        """
        people = people or []
        category = (category or "personal").lower().strip()
        importance = (importance or "normal").lower().strip()

        if custom_alerts:
            return self._build_custom_alerts(title, start_datetime, importance, custom_alerts)

        dispatch = {
            "birthday":  self._birthday_alerts,
            "meeting":   self._meeting_alerts,
            "deadline":  self._deadline_alerts,
            "travel":    self._travel_alerts,
            "health":    self._health_alerts,
            "workout":   self._workout_alerts,
            "holiday":   self._holiday_alerts,
            "personal":  self._personal_social_alerts,
            "social":    self._personal_social_alerts,
            "work":      self._meeting_alerts,   # work follows meeting rules
        }

        handler = dispatch.get(category, self._default_alerts)

        if category == "birthday":
            return handler(title, importance, start_datetime, people)
        elif category in ("personal", "social"):
            return handler(title, importance, start_datetime)
        elif category == "holiday":
            return handler(title, start_datetime)
        else:
            return handler(title, importance, start_datetime)

    # ──────────────────────────────────────────────────────────────────────
    # BIRTHDAY RULES
    # ──────────────────────────────────────────────────────────────────────
    def _birthday_alerts(
        self,
        title: str,
        importance: str,
        event_date: datetime,
        people: List[str],
    ) -> List[ScheduledAlert]:
        """
        IMPORTANT BIRTHDAY (high / critical):
          Alert 1 → Day BEFORE at 09:00 AM
          Alert 2 → Day OF    at 09:00 AM
          Alert 3 → Day OF    at 09:00 PM

        NORMAL BIRTHDAY (normal / low):
          Alert 1 → Day BEFORE at 09:00 PM
        """
        person = people[0] if people else (
            title.replace("Birthday", "").replace("birthday", "").strip(" 's")
        )
        bday = event_date.date()
        alerts: List[ScheduledAlert] = []

        if importance in ("critical", "high"):
            # ── Alert 1: Day before, 09:00 AM ──────────────────────────
            alerts.append(ScheduledAlert(
                alert_type="day_before_morning",
                fire_at=datetime.combine(bday - timedelta(days=1), dt_time(9, 0, 0)),
                message=(
                    f"🎂 Tomorrow is {person}'s birthday! "
                    f"Plan ahead — get a gift, write a card, or make a reservation."
                ),
                priority="high",
            ))
            # ── Alert 2: Day of, 09:00 AM ───────────────────────────────
            alerts.append(ScheduledAlert(
                alert_type="day_of_morning",
                fire_at=datetime.combine(bday, dt_time(9, 0, 0)),
                message=(
                    f"🎂 Good morning! Today is {person}'s birthday! "
                    f"Don't forget to wish them — call, message, or celebrate!"
                ),
                priority="high",
            ))
            # ── Alert 3: Day of, 09:00 PM ───────────────────────────────
            alerts.append(ScheduledAlert(
                alert_type="day_of_evening",
                fire_at=datetime.combine(bday, dt_time(21, 0, 0)),
                message=(
                    f"🎂 Good evening! Have you wished {person} a happy birthday yet? "
                    f"There's still time tonight!"
                ),
                priority="normal",
            ))

        else:
            # ── Normal birthday: Day BEFORE at 09:00 PM ─────────────────
            alerts.append(ScheduledAlert(
                alert_type="day_before_evening",
                fire_at=datetime.combine(bday - timedelta(days=1), dt_time(21, 0, 0)),
                message=f"🎂 Reminder: Tomorrow is {person}'s birthday — send them a message!",
                priority="normal",
            ))

        return alerts

    # ──────────────────────────────────────────────────────────────────────
    # MEETING / WORK RULES
    # ──────────────────────────────────────────────────────────────────────
    def _meeting_alerts(
        self, title: str, importance: str, start: datetime
    ) -> List[ScheduledAlert]:
        alerts: List[ScheduledAlert] = []
        now = datetime.now()

        def _add(dt: datetime, atype: str, msg: str, pri: str):
            if dt > now:
                alerts.append(ScheduledAlert(alert_type=atype, fire_at=dt, message=msg, priority=pri))

        if importance == "critical":
            _add(
                start - timedelta(days=1),
                "day_before",
                f"📅 Tomorrow: {title} at {start.strftime('%I:%M %p')}. Prep now — review any materials.",
                "high",
            )
            _add(
                start - timedelta(hours=2),
                "2hr_before",
                f"📅 In 2 hours: {title}. Time to review your prep.",
                "high",
            )
            _add(
                start - timedelta(minutes=15),
                "15min_before",
                f"🔴 Starting in 15 minutes: {title}",
                "critical",
            )
        elif importance == "high":
            _add(
                start - timedelta(hours=1),
                "1hr_before",
                f"📅 In 1 hour: {title} at {start.strftime('%I:%M %p')}",
                "high",
            )
            _add(
                start - timedelta(minutes=15),
                "15min_before",
                f"📅 Starting in 15 minutes: {title}",
                "high",
            )
        elif importance == "normal":
            _add(
                start - timedelta(minutes=30),
                "30min_before",
                f"📅 In 30 minutes: {title}",
                "normal",
            )
        else:  # low
            _add(
                start - timedelta(minutes=10),
                "10min_before",
                f"📅 {title} is starting soon",
                "low",
            )

        return alerts

    # ──────────────────────────────────────────────────────────────────────
    # DEADLINE RULES
    # ──────────────────────────────────────────────────────────────────────
    def _deadline_alerts(
        self, title: str, importance: str, deadline: datetime
    ) -> List[ScheduledAlert]:
        alerts: List[ScheduledAlert] = []
        now = datetime.now()
        ddl_date = deadline.date()

        schedule = {
            "critical": [
                (7,  9, 0,  f"⚠️ 1 week until deadline: {title}",      "normal"),
                (3,  9, 0,  f"⚠️ 3 days left for: {title}",            "high"),
                (1,  9, 0,  f"🔴 Tomorrow is the deadline: {title}!",   "high"),
                (0,  9, 0,  f"🔴 TODAY is the deadline: {title}",       "critical"),
            ],
            "high": [
                (3,  9, 0,  f"⚠️ 3 days until deadline: {title}",      "normal"),
                (1,  9, 0,  f"🔴 Tomorrow: deadline for {title}",       "high"),
                (0,  9, 0,  f"🔴 Today is the deadline: {title}",       "high"),
            ],
            "normal": [
                (1,  9, 0,  f"⏰ Tomorrow: deadline for {title}",       "normal"),
                (0,  9, 0,  f"⏰ Today: deadline for {title}",          "high"),
            ],
            "low": [
                (0,  9, 0,  f"📌 Today: {title} is due",               "low"),
            ],
        }

        for days_before, h, m, msg, pri in schedule.get(importance, schedule["normal"]):
            fire_dt = datetime.combine(ddl_date - timedelta(days=days_before), dt_time(h, m, 0))
            if fire_dt > now:
                alerts.append(ScheduledAlert(
                    alert_type=f"{days_before}d_before" if days_before > 0 else "day_of",
                    fire_at=fire_dt,
                    message=msg,
                    priority=pri,
                ))

        return alerts

    # ──────────────────────────────────────────────────────────────────────
    # TRAVEL / FLIGHT RULES
    # ──────────────────────────────────────────────────────────────────────
    def _travel_alerts(
        self, title: str, importance: str, departure: datetime
    ) -> List[ScheduledAlert]:
        alerts: List[ScheduledAlert] = []
        now = datetime.now()

        def _add(dt: datetime, atype: str, msg: str, pri: str):
            if dt > now:
                alerts.append(ScheduledAlert(alert_type=atype, fire_at=dt, message=msg, priority=pri))

        _add(
            datetime.combine(departure.date() - timedelta(days=1), dt_time(20, 0, 0)),
            "day_before_evening",
            f"✈️ Tomorrow: {title}. Bags packed? Check-in open? Documents ready?",
            "high",
        )
        _add(
            departure - timedelta(hours=3),
            "3hr_before",
            f"✈️ In 3 hours: {title}. Time to head to the airport.",
            "high",
        )
        _add(
            departure - timedelta(hours=2),
            "2hr_before",
            f"✈️ 2 hours to departure: {title}. Leave now if you haven't!",
            "critical",
        )

        return alerts

    # ──────────────────────────────────────────────────────────────────────
    # HEALTH / MEDICAL RULES
    # ──────────────────────────────────────────────────────────────────────
    def _health_alerts(
        self, title: str, importance: str, start: datetime
    ) -> List[ScheduledAlert]:
        alerts: List[ScheduledAlert] = []
        now = datetime.now()

        day_before_eve = datetime.combine(start.date() - timedelta(days=1), dt_time(18, 0, 0))
        if day_before_eve > now:
            alerts.append(ScheduledAlert(
                alert_type="day_before_evening",
                fire_at=day_before_eve,
                message=f"🏥 Tomorrow: {title}. Any fasting or special prep required?",
                priority="high",
            ))

        two_hr = start - timedelta(hours=2)
        if two_hr > now:
            alerts.append(ScheduledAlert(
                alert_type="2hr_before",
                fire_at=two_hr,
                message=f"🏥 In 2 hours: {title}. Time to prepare.",
                priority="high",
            ))

        return alerts

    # ──────────────────────────────────────────────────────────────────────
    # WORKOUT RULES
    # ──────────────────────────────────────────────────────────────────────
    def _workout_alerts(
        self, title: str, importance: str, start: datetime
    ) -> List[ScheduledAlert]:
        alerts: List[ScheduledAlert] = []
        now = datetime.now()
        thirty = start - timedelta(minutes=30)
        if thirty > now:
            alerts.append(ScheduledAlert(
                alert_type="30min_before",
                fire_at=thirty,
                message=f"💪 30 minutes until {title}. Time to get ready!",
                priority="normal",
            ))
        return alerts

    # ──────────────────────────────────────────────────────────────────────
    # HOLIDAY / ALL-DAY RULES
    # ──────────────────────────────────────────────────────────────────────
    def _holiday_alerts(self, title: str, start: datetime) -> List[ScheduledAlert]:
        alerts: List[ScheduledAlert] = []
        now = datetime.now()
        day_before_8am = datetime.combine(start.date() - timedelta(days=1), dt_time(8, 0, 0))
        if day_before_8am > now:
            alerts.append(ScheduledAlert(
                alert_type="day_before_morning",
                fire_at=day_before_8am,
                message=f"📅 Tomorrow: {title}",
                priority="low",
            ))
        return alerts

    # ──────────────────────────────────────────────────────────────────────
    # PERSONAL / SOCIAL RULES
    # ──────────────────────────────────────────────────────────────────────
    def _personal_social_alerts(
        self, title: str, importance: str, start: datetime
    ) -> List[ScheduledAlert]:
        alerts: List[ScheduledAlert] = []
        now = datetime.now()

        if importance in ("critical", "high"):
            day_before_9am = datetime.combine(start.date() - timedelta(days=1), dt_time(9, 0, 0))
            if day_before_9am > now:
                alerts.append(ScheduledAlert(
                    alert_type="day_before_morning",
                    fire_at=day_before_9am,
                    message=f"📌 Tomorrow: {title}",
                    priority="normal",
                ))
            one_hr = start - timedelta(hours=1)
            if one_hr > now:
                alerts.append(ScheduledAlert(
                    alert_type="1hr_before",
                    fire_at=one_hr,
                    message=f"📌 In 1 hour: {title}",
                    priority="high",
                ))
        else:
            one_hr = start - timedelta(hours=1)
            if one_hr > now:
                alerts.append(ScheduledAlert(
                    alert_type="1hr_before",
                    fire_at=one_hr,
                    message=f"📌 In 1 hour: {title}",
                    priority="normal",
                ))

        return alerts

    # ──────────────────────────────────────────────────────────────────────
    # DEFAULT FALLBACK
    # ──────────────────────────────────────────────────────────────────────
    def _default_alerts(
        self, title: str, importance: str, start: datetime
    ) -> List[ScheduledAlert]:
        alerts: List[ScheduledAlert] = []
        now = datetime.now()
        thirty = start - timedelta(minutes=30)
        if thirty > now:
            alerts.append(ScheduledAlert(
                alert_type="30min_before",
                fire_at=thirty,
                message=f"⏰ In 30 minutes: {title}",
                priority="normal",
            ))
        return alerts

    # ──────────────────────────────────────────────────────────────────────
    # CUSTOM ALERT BUILDER (user / agent overrides)
    # ──────────────────────────────────────────────────────────────────────
    def _build_custom_alerts(
        self,
        title: str,
        start_datetime: datetime,
        importance: str,
        custom_alerts: List[Dict],
    ) -> List[ScheduledAlert]:
        """
        Build alerts from explicit agent/user specifications.

        Each spec dict supports:
          - fire_at (ISO datetime string) — absolute datetime
          - offset_days (int) + time (HH:MM) — relative to event date
          - offset_hours (int) — relative to start_datetime
          - offset_minutes (int) — relative to start_datetime
          - message (str) — override message
          - priority (str) — override priority
        """
        alerts: List[ScheduledAlert] = []
        for spec in custom_alerts:
            try:
                if "fire_at" in spec:
                    fire_dt = datetime.fromisoformat(spec["fire_at"])
                elif "offset_days" in spec:
                    h, m = map(int, spec.get("time", "09:00").split(":"))
                    fire_dt = datetime.combine(
                        start_datetime.date() + timedelta(days=int(spec["offset_days"])),
                        dt_time(h, m, 0),
                    )
                elif "offset_hours" in spec:
                    fire_dt = start_datetime + timedelta(hours=float(spec["offset_hours"]))
                elif "offset_minutes" in spec:
                    fire_dt = start_datetime + timedelta(minutes=float(spec["offset_minutes"]))
                else:
                    continue

                alerts.append(ScheduledAlert(
                    alert_type="custom",
                    fire_at=fire_dt,
                    message=spec.get("message", f"⏰ Reminder: {title}"),
                    priority=spec.get("priority", importance),
                ))
            except Exception as e:
                logger.warning(f"Skipping malformed custom alert spec: {spec} — {e}")

        return alerts
