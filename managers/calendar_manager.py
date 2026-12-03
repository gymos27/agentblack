"""
AgentBlack Calendar Manager — Core Calendar Engine
===================================================
Full-featured calendar system:
  - CRUD for events (single, all-day, multi-day, recurring)
  - Automatic alert chain generation via AlertIntelligenceEngine
  - Conflict detection across calendar events
  - Background polling thread (3-minute interval)
  - Yearly birthday recurrence shortcut
"""

from __future__ import annotations

import calendar as cal_mod
import json
import logging
import sqlite3
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from managers.alert_intelligence import AlertIntelligenceEngine, ScheduledAlert

logger = logging.getLogger("agent_black.managers.calendar_manager")

# ─── Category colour map (Google Calendar style) ────────────────────────────
CATEGORY_COLORS: Dict[str, str] = {
    "birthday":  "#FF69B4",
    "meeting":   "#4285F4",
    "deadline":  "#EA4335",
    "travel":    "#34A853",
    "health":    "#FF6D00",
    "personal":  "#8E24AA",
    "social":    "#00ACC1",
    "holiday":   "#F4511E",
    "workout":   "#43A047",
    "work":      "#1A73E8",
}

# ─── Data models ─────────────────────────────────────────────────────────────

@dataclass
class RecurrenceRule:
    freq: str                              # daily / weekly / monthly / yearly
    interval: int = 1
    days_of_week: List[int] = field(default_factory=list)   # 0=Mon … 6=Sun
    day_of_month: Optional[int] = None
    month_of_year: Optional[int] = None
    end_type: str = "never"                # never / until_date / after_count
    until_date: Optional[str] = None       # ISO date
    max_occurrences: Optional[int] = None

    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict) -> "RecurrenceRule":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class CalendarEvent:
    id: str
    title: str
    category: str
    importance: str
    is_all_day: bool
    start_datetime: str        # ISO8601 local
    end_datetime: str          # ISO8601 local
    location: str = ""
    description: str = ""
    people: List[str] = field(default_factory=list)
    color_label: str = ""
    status: str = "active"    # active / cancelled / completed
    recurrence_rule: Optional[Dict] = None
    created_at: str = ""
    updated_at: str = ""
    metadata: Dict = field(default_factory=dict)

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "CalendarEvent":
        return cls(
            id=row["id"],
            title=row["title"],
            category=row["category"],
            importance=row["importance"],
            is_all_day=bool(row["is_all_day"]),
            start_datetime=row["start_datetime"],
            end_datetime=row["end_datetime"],
            location=row["location"] or "",
            description=row["description"] or "",
            people=json.loads(row["people"]) if row["people"] else [],
            color_label=row["color_label"] or "",
            status=row["status"],
            recurrence_rule=json.loads(row["recurrence_rule"]) if row["recurrence_rule"] else None,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            metadata=json.loads(row["metadata"]) if row["metadata"] else {},
        )


# ─── Calendar Manager ────────────────────────────────────────────────────────

class CalendarManager:
    """
    Core calendar engine for AgentBlack.

    Handles CRUD, recurring occurrence generation, conflict detection,
    alert chain generation via AIE, and the background 3-minute poll thread.
    """

    POLL_INTERVAL_SECONDS = 180   # 3 minutes

    def __init__(self, config: Dict[str, Any], data_path: Path) -> None:
        self.config = config
        self.data_path = data_path
        self.db_path = data_path / "calendar.db"
        self.aie = AlertIntelligenceEngine()
        self.system_notifier: Optional[Any] = None

        self._stop_event = threading.Event()
        self._notifier_thread: Optional[threading.Thread] = None

        self._init_db()
        logger.info("CalendarManager initialised — db: %s", self.db_path)

    # ── DB helpers ───────────────────────────────────────────────────────────

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _init_db(self) -> None:
        with self._conn() as c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS calendar_events (
                    id              TEXT PRIMARY KEY,
                    title           TEXT NOT NULL,
                    category        TEXT NOT NULL,
                    importance      TEXT NOT NULL DEFAULT 'normal',
                    is_all_day      INTEGER NOT NULL DEFAULT 0,
                    start_datetime  TEXT NOT NULL,
                    end_datetime    TEXT NOT NULL,
                    location        TEXT DEFAULT '',
                    description     TEXT DEFAULT '',
                    people          TEXT DEFAULT '[]',
                    color_label     TEXT DEFAULT '',
                    status          TEXT NOT NULL DEFAULT 'active',
                    recurrence_rule TEXT,
                    created_at      TEXT NOT NULL,
                    updated_at      TEXT NOT NULL,
                    metadata        TEXT DEFAULT '{}'
                );

                CREATE TABLE IF NOT EXISTS calendar_alerts (
                    id           TEXT PRIMARY KEY,
                    event_id     TEXT NOT NULL,
                    alert_type   TEXT NOT NULL,
                    fire_at      TEXT NOT NULL,
                    message      TEXT NOT NULL,
                    priority     TEXT NOT NULL DEFAULT 'normal',
                    status       TEXT NOT NULL DEFAULT 'pending',
                    snooze_until TEXT,
                    fired_at     TEXT,
                    created_at   TEXT NOT NULL,
                    FOREIGN KEY (event_id) REFERENCES calendar_events(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS recurring_occurrences (
                    id              TEXT PRIMARY KEY,
                    parent_event_id TEXT NOT NULL,
                    occurrence_date TEXT NOT NULL,
                    status          TEXT NOT NULL DEFAULT 'pending',
                    FOREIGN KEY (parent_event_id) REFERENCES calendar_events(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS alert_responses (
                    id           TEXT PRIMARY KEY,
                    alert_id     TEXT NOT NULL,
                    response     TEXT NOT NULL,
                    snooze_mins  INTEGER,
                    responded_at TEXT NOT NULL,
                    FOREIGN KEY (alert_id) REFERENCES calendar_alerts(id)
                );

                CREATE INDEX IF NOT EXISTS idx_alerts_fire_at
                    ON calendar_alerts(fire_at, status);
                CREATE INDEX IF NOT EXISTS idx_events_start
                    ON calendar_events(start_datetime, status);
            """)
            c.commit()

    # ── Notifier integration ─────────────────────────────────────────────────

    def set_system_notifier(self, notifier: Any) -> None:
        self.system_notifier = notifier

    def start_notifier_thread(self) -> None:
        """Start the background alert polling thread (3-minute interval)."""
        self._stop_event.clear()
        self._notifier_thread = threading.Thread(
            target=self._notifier_loop, daemon=True, name="CalendarNotifier"
        )
        self._notifier_thread.start()
        logger.info("Calendar notifier thread started (poll every %ds)", self.POLL_INTERVAL_SECONDS)

    def stop_notifier_thread(self) -> None:
        self._stop_event.set()

    def _notifier_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self._fire_due_alerts()
            except Exception as exc:
                logger.error("CalendarNotifier error: %s", exc, exc_info=True)
            # Sleep in 10-second slices so we can stop quickly
            for _ in range(self.POLL_INTERVAL_SECONDS // 10):
                if self._stop_event.is_set():
                    return
                time.sleep(10)

    def _fire_due_alerts(self) -> None:
        due = self._get_due_alert_rows() + self._get_snoozed_due_rows()
        for row in due:
            self._dispatch_alert(dict(row))

    def _dispatch_alert(self, a: Dict) -> None:
        alert_id = a["id"]
        self._mark_alert_fired(alert_id)
        logger.info("Firing calendar alert %s — %s", alert_id, a.get("message", "")[:60])

        if self.system_notifier:
            self.system_notifier.add_notification({
                "id": f"cal_{alert_id}",
                "type": "calendar_alert",
                "calendar_alert_id": alert_id,
                "event_id": a.get("event_id"),
                "message": a.get("message", "📅 Calendar reminder"),
                "priority": a.get("priority", "normal"),
                "count": 1,
                "play_sound": True,
                "play_sound_once": a.get("priority") in ("critical", "high"),
            })
        else:
            print(f"\n📅 CALENDAR ALERT\n{a.get('message', '')}\n"
                  "  Type: accept | dismiss | snooze\n")

    # ── Event CRUD ───────────────────────────────────────────────────────────

    def add_event(
        self,
        title: str,
        category: str,
        importance: str,
        start_datetime: datetime,
        end_datetime: Optional[datetime] = None,
        is_all_day: bool = False,
        location: str = "",
        description: str = "",
        people: Optional[List[str]] = None,
        recurrence_rule: Optional[Dict] = None,
        custom_alerts: Optional[List[Dict]] = None,
        metadata: Optional[Dict] = None,
    ) -> Dict[str, Any]:
        """Create a new calendar event and auto-generate its alert chain."""
        people = people or []
        metadata = metadata or {}
        category = category.lower()
        importance = importance.lower()

        if end_datetime is None:
            end_datetime = start_datetime if is_all_day else start_datetime + timedelta(hours=1)

        color = CATEGORY_COLORS.get(category, "#757575")
        now_iso = datetime.now().isoformat()
        event_id = str(uuid.uuid4())

        with self._conn() as c:
            c.execute("""
                INSERT INTO calendar_events
                (id, title, category, importance, is_all_day, start_datetime,
                 end_datetime, location, description, people, color_label,
                 status, recurrence_rule, created_at, updated_at, metadata)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                event_id, title, category, importance,
                1 if is_all_day else 0,
                start_datetime.isoformat(), end_datetime.isoformat(),
                location, description,
                json.dumps(people), color, "active",
                json.dumps(recurrence_rule) if recurrence_rule else None,
                now_iso, now_iso, json.dumps(metadata),
            ))
            c.commit()

        # Generate smart alert chain
        alert_chain = self.aie.generate_alert_chain(
            event_id=event_id,
            title=title,
            category=category,
            importance=importance,
            start_datetime=start_datetime,
            is_all_day=is_all_day,
            people=people,
            custom_alerts=custom_alerts,
        )
        self._save_alert_chain(event_id, alert_chain)

        # Generate recurring occurrences (1-year look-ahead)
        if recurrence_rule:
            self._generate_occurrences(event_id, start_datetime, recurrence_rule)

        conflicts = self._detect_conflicts(start_datetime, end_datetime, exclude_id=event_id)

        return {
            "success": True,
            "event_id": event_id,
            "title": title,
            "category": category,
            "importance": importance,
            "start": start_datetime.isoformat(),
            "end": end_datetime.isoformat(),
            "alerts_scheduled": len(alert_chain),
            "alert_times": [a.fire_at.strftime("%Y-%m-%d %I:%M %p") for a in alert_chain],
            "conflicts": conflicts,
            "recurring": recurrence_rule is not None,
        }

    def update_event(self, event_id: str, **kwargs) -> Dict[str, Any]:
        """Update an event field(s) and regenerate its alert chain."""
        with self._conn() as c:
            row = c.execute(
                "SELECT * FROM calendar_events WHERE id=? AND status!='cancelled'",
                (event_id,),
            ).fetchone()
            if not row:
                return {"success": False, "error": f"Event {event_id!r} not found"}

            event = CalendarEvent.from_row(row)

        # Apply updates
        for key, value in kwargs.items():
            if hasattr(event, key):
                setattr(event, key, value)
        event.updated_at = datetime.now().isoformat()

        with self._conn() as c:
            c.execute("""
                UPDATE calendar_events SET
                    title=?, category=?, importance=?, is_all_day=?,
                    start_datetime=?, end_datetime=?, location=?, description=?,
                    people=?, color_label=?, status=?, recurrence_rule=?,
                    updated_at=?, metadata=?
                WHERE id=?
            """, (
                event.title, event.category, event.importance,
                1 if event.is_all_day else 0,
                event.start_datetime, event.end_datetime,
                event.location, event.description,
                json.dumps(event.people),
                CATEGORY_COLORS.get(event.category, "#757575"),
                event.status,
                json.dumps(event.recurrence_rule) if event.recurrence_rule else None,
                event.updated_at, json.dumps(event.metadata),
                event_id,
            ))
            # Drop pending alerts; keep fired/dismissed history
            c.execute(
                "DELETE FROM calendar_alerts WHERE event_id=? AND status='pending'",
                (event_id,),
            )
            c.commit()

        # Regenerate alerts
        start_dt = datetime.fromisoformat(event.start_datetime)
        chain = self.aie.generate_alert_chain(
            event_id=event_id,
            title=event.title,
            category=event.category,
            importance=event.importance,
            start_datetime=start_dt,
            is_all_day=event.is_all_day,
            people=event.people,
            custom_alerts=kwargs.get("custom_alerts"),
        )
        self._save_alert_chain(event_id, chain)

        return {"success": True, "event_id": event_id, "alerts_regenerated": len(chain)}

    def delete_event(self, event_id: str) -> Dict[str, Any]:
        """Soft-delete event (status=cancelled) and purge its pending alerts."""
        with self._conn() as c:
            row = c.execute("SELECT title FROM calendar_events WHERE id=?", (event_id,)).fetchone()
            if not row:
                return {"success": False, "error": f"Event {event_id!r} not found"}
            c.execute(
                "UPDATE calendar_events SET status='cancelled', updated_at=? WHERE id=?",
                (datetime.now().isoformat(), event_id),
            )
            c.execute("DELETE FROM calendar_alerts WHERE event_id=? AND status='pending'", (event_id,))
            c.commit()
        return {"success": True, "deleted": row["title"]}

    def get_event(self, event_id: str) -> Optional[Dict[str, Any]]:
        """Return full event details including all scheduled alerts."""
        parent_id = event_id
        occurrence_date_str = None
        if "_" in event_id and len(event_id.split("_")) == 2:
            parent_id, occurrence_date_str = event_id.split("_")

        with self._conn() as c:
            row = c.execute(
                "SELECT * FROM calendar_events WHERE id=?", (parent_id,)
            ).fetchone()
            if not row:
                return None
            event = CalendarEvent.from_row(row)
            alerts = c.execute(
                "SELECT * FROM calendar_alerts WHERE event_id=? ORDER BY fire_at",
                (parent_id,),
            ).fetchall()

        start_datetime = event.start_datetime
        end_datetime = event.end_datetime
        if occurrence_date_str:
            try:
                start_dt = datetime.fromisoformat(event.start_datetime)
                end_dt = datetime.fromisoformat(event.end_datetime)
                duration = end_dt - start_dt
                occ_date = date.fromisoformat(occurrence_date_str)
                new_start_dt = datetime.combine(occ_date, start_dt.time())
                new_end_dt = new_start_dt + duration
                start_datetime = new_start_dt.isoformat()
                end_datetime = new_end_dt.isoformat()
            except Exception as e:
                logger.error("Error setting occurrence date: %s", e)

        return {
            "id": event_id,
            "parent_event_id": parent_id if occurrence_date_str else None,
            "title": event.title,
            "category": event.category,
            "importance": event.importance,
            "is_all_day": event.is_all_day,
            "start": start_datetime,
            "end": end_datetime,
            "location": event.location,
            "description": event.description,
            "people": event.people,
            "color": event.color_label,
            "status": event.status,
            "recurrence": event.recurrence_rule,
            "alerts": [
                {
                    "id": a["id"],
                    "type": a["alert_type"],
                    "fire_at": a["fire_at"],
                    "message": a["message"],
                    "priority": a["priority"],
                    "status": a["status"],
                }
                for a in alerts
            ],
        }

    # ── Views ────────────────────────────────────────────────────────────────

    def list_events(
        self,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        category: Optional[str] = None,
        importance: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        # Lazily expand recurrences if end_date is specified
        if end_date:
            self._ensure_occurrences_expanded(end_date)

        start_dt_str = datetime.combine(start_date, datetime.min.time()).isoformat() if start_date else None
        end_dt_str = datetime.combine(end_date, datetime.max.time()).isoformat() if end_date else None

        events_dict = {}

        # 1. Fetch non-recurring events and parent recurring events
        query_events = "SELECT * FROM calendar_events WHERE status='active'"
        params_events: list = []
        if category:
            query_events += " AND category=?"
            params_events.append(category.lower())
        if importance:
            query_events += " AND importance=?"
            params_events.append(importance.lower())

        with self._conn() as c:
            rows_events = c.execute(query_events, params_events).fetchall()

        for r in rows_events:
            e = CalendarEvent.from_row(r)
            if not e.recurrence_rule:
                if start_dt_str and e.end_datetime < start_dt_str:
                    continue
                if end_dt_str and e.start_datetime > end_dt_str:
                    continue
                events_dict[e.id] = self._fmt(r)
            else:
                # Parent event represents the first occurrence
                if start_dt_str and e.end_datetime < start_dt_str:
                    continue
                if end_dt_str and e.start_datetime > end_dt_str:
                    continue
                events_dict[e.id] = self._fmt(r)

        # 2. Fetch occurrences in the range
        if start_date and end_date:
            query_occ = """
                SELECT r.occurrence_date, e.*
                FROM recurring_occurrences r
                JOIN calendar_events e ON r.parent_event_id = e.id
                WHERE e.status='active'
                  AND r.occurrence_date >= ?
                  AND r.occurrence_date <= ?
            """
            params_occ = [start_date.isoformat(), end_date.isoformat()]
            if category:
                query_occ += " AND e.category=?"
                params_occ.append(category.lower())
            if importance:
                query_occ += " AND e.importance=?"
                params_occ.append(importance.lower())

            with self._conn() as c:
                rows_occ = c.execute(query_occ, params_occ).fetchall()

            for r in rows_occ:
                parent_id = r["id"]
                occ_date_str = r["occurrence_date"]
                virt_id = f"{parent_id}_{occ_date_str}"
                
                start_dt = datetime.fromisoformat(r["start_datetime"])
                end_dt = datetime.fromisoformat(r["end_datetime"])
                duration = end_dt - start_dt
                
                occ_date = date.fromisoformat(occ_date_str)
                new_start_dt = datetime.combine(occ_date, start_dt.time())
                new_end_dt = new_start_dt + duration
                
                evt_fmt = self._fmt(r)
                evt_fmt["id"] = virt_id
                evt_fmt["parent_event_id"] = parent_id
                evt_fmt["start"] = new_start_dt.isoformat()
                evt_fmt["end"] = new_end_dt.isoformat()
                
                friendly = (
                    new_start_dt.strftime("%B %d, %Y")
                    if r["is_all_day"]
                    else new_start_dt.strftime("%B %d, %Y %I:%M %p")
                )
                evt_fmt["start_friendly"] = friendly
                evt_fmt["recurring_occurrence"] = True
                
                events_dict[virt_id] = evt_fmt

        sorted_events = sorted(events_dict.values(), key=lambda x: x["start"])
        return sorted_events[:limit]

    def get_agenda(self, days_ahead: int = 7) -> Dict[str, Any]:
        today = date.today()
        events = self.list_events(start_date=today, end_date=today + timedelta(days=days_ahead), limit=200)
        grouped: Dict[str, list] = {}
        for e in events:
            day = e["start"][:10]
            grouped.setdefault(day, []).append(e)
        return {"from": today.isoformat(), "to": (today + timedelta(days=days_ahead)).isoformat(),
                "total_events": len(events), "days": grouped}

    def view_day(self, target_date: date) -> Dict[str, Any]:
        events = self.list_events(start_date=target_date, end_date=target_date, limit=100)
        return {"date": target_date.isoformat(), "weekday": target_date.strftime("%A"),
                "events": events, "total": len(events)}

    def view_week(self, target_date: date) -> Dict[str, Any]:
        monday = target_date - timedelta(days=target_date.weekday())
        sunday = monday + timedelta(days=6)
        events = self.list_events(start_date=monday, end_date=sunday, limit=200)
        days: Dict[str, Any] = {}
        d = monday
        while d <= sunday:
            key = d.isoformat()
            days[key] = {
                "weekday": d.strftime("%A"),
                "events": [e for e in events if e["start"][:10] == key],
            }
            d += timedelta(days=1)
        return {"week_of": monday.isoformat(), "days": days}

    def view_month(self, year: int, month: int) -> Dict[str, Any]:
        first = date(year, month, 1)
        last = date(year, month, cal_mod.monthrange(year, month)[1])
        events = self.list_events(start_date=first, end_date=last, limit=500)
        return {
            "month": first.strftime("%B %Y"),
            "total_events": len(events),
            "events": events,
        }

    def search_events(self, query: str) -> List[Dict[str, Any]]:
        like = f"%{query}%"
        with self._conn() as c:
            rows = c.execute("""
                SELECT * FROM calendar_events
                WHERE status='active'
                  AND (title LIKE ? OR description LIKE ? OR people LIKE ? OR location LIKE ?)
                ORDER BY start_datetime ASC LIMIT 50
            """, (like, like, like, like)).fetchall()
        return [self._fmt(r) for r in rows]

    def get_upcoming(self, limit: int = 5) -> List[Dict[str, Any]]:
        now = datetime.now().isoformat()
        with self._conn() as c:
            rows = c.execute("""
                SELECT * FROM calendar_events
                WHERE status='active' AND start_datetime >= ?
                ORDER BY start_datetime ASC LIMIT ?
            """, (now, limit)).fetchall()
        return [self._fmt(r) for r in rows]

    def check_conflicts(self, start: datetime, end: datetime,
                        exclude_id: Optional[str] = None) -> List[Dict]:
        return self._detect_conflicts(start, end, exclude_id)

    # ── Birthday shortcut ────────────────────────────────────────────────────

    def add_birthday(
        self,
        name: str,
        birth_month: int,
        birth_day: int,
        importance: str = "normal",
    ) -> Dict[str, Any]:
        """
        Add a birthday with automatic yearly recurrence and smart alert chain.
        Importance 'high'/'critical' = important birthday (3 alerts).
        Importance 'normal'/'low'   = normal birthday (1 alert night before).
        """
        today = date.today()
        bday = date(today.year, birth_month, birth_day)
        if bday < today:
            bday = date(today.year + 1, birth_month, birth_day)

        result = self.add_event(
            title=f"{name}'s Birthday",
            category="birthday",
            importance=importance,
            start_datetime=datetime.combine(bday, datetime.min.time()),
            end_datetime=datetime.combine(bday, datetime.min.time()),
            is_all_day=True,
            people=[name],
            recurrence_rule={
                "freq": "yearly",
                "interval": 1,
                "month_of_year": birth_month,
                "day_of_month": birth_day,
                "end_type": "never",
            },
        )
        result["birthday_for"] = name
        result["next_birthday"] = bday.isoformat()
        return result

    # ── Alert management ─────────────────────────────────────────────────────

    def snooze_alert(self, alert_id: str, snooze_minutes: int) -> Dict[str, Any]:
        snooze_until = (datetime.now() + timedelta(minutes=snooze_minutes)).isoformat()
        with self._conn() as c:
            # Graceful check: alert must exist and be in a snoozable state
            row = c.execute(
                "SELECT id, status FROM calendar_alerts WHERE id=?",
                (alert_id,),
            ).fetchone()
            if not row:
                return {"success": False, "error": "Alert not found or has been rescheduled"}
            if row["status"] in ("dismissed", "fired"):
                return {"success": False, "error": f"Alert is already '{row['status']}' and cannot be snoozed"}

            c.execute(
                "UPDATE calendar_alerts SET status='snoozed', snooze_until=? WHERE id=?",
                (snooze_until, alert_id),
            )
            c.execute(
                "INSERT INTO alert_responses (id,alert_id,response,snooze_mins,responded_at) "
                "VALUES (?,?,?,?,?)",
                (str(uuid.uuid4()), alert_id, "snooze", snooze_minutes, datetime.now().isoformat()),
            )
            c.commit()
        return {"success": True, "snoozed_until": snooze_until, "minutes": snooze_minutes}

    def dismiss_alert(self, alert_id: str) -> Dict[str, Any]:
        with self._conn() as c:
            # Graceful check: alert must exist
            row = c.execute(
                "SELECT id, status FROM calendar_alerts WHERE id=?",
                (alert_id,),
            ).fetchone()
            if not row:
                return {"success": False, "error": "Alert not found or has been rescheduled"}
            if row["status"] == "dismissed":
                return {"success": True, "note": "Alert was already dismissed"}

            c.execute("UPDATE calendar_alerts SET status='dismissed' WHERE id=?", (alert_id,))
            c.execute(
                "INSERT INTO alert_responses (id,alert_id,response,snooze_mins,responded_at) "
                "VALUES (?,?,?,?,?)",
                (str(uuid.uuid4()), alert_id, "dismiss", None, datetime.now().isoformat()),
            )
            c.commit()
        return {"success": True}

    def list_pending_alerts(self, hours_ahead: int = 24) -> List[Dict[str, Any]]:
        cutoff = (datetime.now() + timedelta(hours=hours_ahead)).isoformat()
        now = datetime.now().isoformat()
        with self._conn() as c:
            rows = c.execute("""
                SELECT a.id, a.alert_type, a.fire_at, a.message, a.priority, a.status, e.title
                FROM calendar_alerts a
                JOIN calendar_events e ON a.event_id = e.id
                WHERE a.status IN ('pending','snoozed')
                  AND a.fire_at >= ?
                  AND a.fire_at <= ?
                  AND e.status = 'active'
                ORDER BY a.fire_at ASC
            """, (now, cutoff)).fetchall()
        return [dict(r) for r in rows]

    # ── Internal helpers ─────────────────────────────────────────────────────

    def _get_due_alert_rows(self) -> list:
        now = datetime.now().isoformat()
        with self._conn() as c:
            return c.execute("""
                SELECT a.*, e.title, e.category, e.importance
                FROM calendar_alerts a
                JOIN calendar_events e ON a.event_id = e.id
                WHERE a.status='pending' AND a.fire_at <= ? AND e.status='active'
                ORDER BY a.fire_at ASC
            """, (now,)).fetchall()

    def _get_snoozed_due_rows(self) -> list:
        now = datetime.now().isoformat()
        with self._conn() as c:
            return c.execute("""
                SELECT a.*, e.title, e.category, e.importance
                FROM calendar_alerts a
                JOIN calendar_events e ON a.event_id = e.id
                WHERE a.status='snoozed' AND a.snooze_until <= ? AND e.status='active'
                ORDER BY a.fire_at ASC
            """, (now,)).fetchall()

    def _mark_alert_fired(self, alert_id: str) -> None:
        with self._conn() as c:
            c.execute(
                "UPDATE calendar_alerts SET status='fired', fired_at=? WHERE id=?",
                (datetime.now().isoformat(), alert_id),
            )
            c.commit()

    def _save_alert_chain(self, event_id: str, alerts: List[ScheduledAlert]) -> None:
        now = datetime.now().isoformat()
        with self._conn() as c:
            for a in alerts:
                c.execute("""
                    INSERT INTO calendar_alerts
                    (id, event_id, alert_type, fire_at, message, priority, status, created_at)
                    VALUES (?,?,?,?,?,?,?,?)
                """, (
                    str(uuid.uuid4()), event_id, a.alert_type,
                    a.fire_at.isoformat(), a.message, a.priority, "pending", now,
                ))
            c.commit()

    def _detect_conflicts(
        self, start: datetime, end: datetime, exclude_id: Optional[str]
    ) -> List[Dict]:
        query = """
            SELECT id, title, start_datetime, end_datetime, category
            FROM calendar_events
            WHERE status='active'
              AND is_all_day = 0
              AND start_datetime < ?
              AND end_datetime > ?
        """
        params: list = [end.isoformat(), start.isoformat()]
        if exclude_id:
            query += " AND id != ?"
            params.append(exclude_id)

        with self._conn() as c:
            rows = c.execute(query, params).fetchall()

        return [
            {"id": r["id"], "title": r["title"],
             "start": r["start_datetime"], "end": r["end_datetime"],
             "category": r["category"]}
            for r in rows
        ]

    def _generate_occurrences(
        self, event_id: str, start: datetime, rule: Dict, look_ahead_days: int = 365
    ) -> None:
        """Pre-generate recurring occurrence dates for 1 year."""
        freq = rule.get("freq", "yearly")
        interval = int(rule.get("interval", 1))
        end_type = rule.get("end_type", "never")
        max_occ = rule.get("max_occurrences")
        until = rule.get("until_date")

        occurrences = []
        current = start.date()
        boundary = current + timedelta(days=look_ahead_days)
        count = 0

        while current <= boundary:
            if end_type == "after_count" and max_occ and count >= max_occ:
                break
            if end_type == "until_date" and until and current > date.fromisoformat(until):
                break

            if count > 0:  # skip the event itself (already stored)
                occurrences.append({
                    "id": str(uuid.uuid4()),
                    "parent_event_id": event_id,
                    "occurrence_date": current.isoformat(),
                    "status": "pending",
                })

            count += 1

            if freq == "daily":
                current += timedelta(days=interval)
            elif freq == "weekly":
                current += timedelta(weeks=interval)
            elif freq == "monthly":
                m = current.month + interval
                y = current.year + (m - 1) // 12
                m = (m - 1) % 12 + 1
                try:
                    current = current.replace(year=y, month=m)
                except ValueError:
                    current = current.replace(
                        year=y, month=m, day=cal_mod.monthrange(y, m)[1]
                    )
            elif freq == "yearly":
                try:
                    current = current.replace(year=current.year + interval)
                except ValueError:
                    current = current.replace(year=current.year + interval, day=28)

        if occurrences:
            with self._conn() as c:
                c.executemany("""
                    INSERT OR IGNORE INTO recurring_occurrences
                    (id, parent_event_id, occurrence_date, status)
                    VALUES (:id, :parent_event_id, :occurrence_date, :status)
                """, occurrences)
                c.commit()

    def _ensure_occurrences_expanded(self, target_date: date) -> None:
        """Ensure all active recurring events are expanded up to target_date."""
        with self._conn() as c:
            events = c.execute(
                "SELECT * FROM calendar_events WHERE status='active' AND recurrence_rule IS NOT NULL"
            ).fetchall()
            
        for row in events:
            event_id = row["id"]
            rule_str = row["recurrence_rule"]
            if not rule_str:
                continue
            try:
                rule = json.loads(rule_str)
            except Exception:
                continue
                
            # Find the maximum pre-generated occurrence date for this event
            with self._conn() as c:
                max_occ = c.execute(
                    "SELECT MAX(occurrence_date) as max_date FROM recurring_occurrences WHERE parent_event_id=?",
                    (event_id,)
                ).fetchone()
                
            start_dt = datetime.fromisoformat(row["start_datetime"])
            
            if max_occ and max_occ["max_date"]:
                max_date = date.fromisoformat(max_occ["max_date"])
            else:
                max_date = start_dt.date()
                
            if max_date < target_date:
                boundary_date = target_date + timedelta(days=365)
                self._generate_more_occurrences(event_id, max_date, start_dt, rule, boundary_date)

    def _get_next_occurrence_date(self, current: date, freq: str, interval: int) -> date:
        if freq == "daily":
            return current + timedelta(days=interval)
        elif freq == "weekly":
            return current + timedelta(weeks=interval)
        elif freq == "monthly":
            m = current.month + interval
            y = current.year + (m - 1) // 12
            m = (m - 1) % 12 + 1
            try:
                return current.replace(year=y, month=m)
            except ValueError:
                import calendar as cal_mod
                return current.replace(year=y, month=m, day=cal_mod.monthrange(y, m)[1])
        elif freq == "yearly":
            try:
                return current.replace(year=current.year + interval)
            except ValueError:
                return current.replace(year=current.year + interval, day=28)
        return current + timedelta(days=1)

    def _generate_more_occurrences(
        self, event_id: str, last_date: date, start_dt: datetime, rule: Dict, boundary: date
    ) -> None:
        freq = rule.get("freq", "yearly")
        interval = int(rule.get("interval", 1))
        end_type = rule.get("end_type", "never")
        max_occ = rule.get("max_occurrences")
        until = rule.get("until_date")

        occurrences = []
        
        with self._conn() as c:
            row_count = c.execute(
                "SELECT COUNT(*) as cnt FROM recurring_occurrences WHERE parent_event_id=?",
                (event_id,)
            ).fetchone()
        count = (row_count["cnt"] if row_count else 0) + 1
            
        current = last_date
        current = self._get_next_occurrence_date(current, freq, interval)

        while current <= boundary:
            if end_type == "after_count" and max_occ and count >= max_occ:
                break
            if end_type == "until_date" and until and current > date.fromisoformat(until):
                break

            occurrences.append({
                "id": str(uuid.uuid4()),
                "parent_event_id": event_id,
                "occurrence_date": current.isoformat(),
                "status": "pending",
            })

            count += 1
            current = self._get_next_occurrence_date(current, freq, interval)

        if occurrences:
            with self._conn() as c:
                c.executemany("""
                    INSERT OR IGNORE INTO recurring_occurrences
                    (id, parent_event_id, occurrence_date, status)
                    VALUES (:id, :parent_event_id, :occurrence_date, :status)
                """, occurrences)
                c.commit()

    def _fmt(self, row: sqlite3.Row) -> Dict[str, Any]:
        """Format a DB row into a clean summary dict."""
        e = CalendarEvent.from_row(row)
        start = datetime.fromisoformat(e.start_datetime)
        friendly = (
            start.strftime("%B %d, %Y")
            if e.is_all_day
            else start.strftime("%B %d, %Y %I:%M %p")
        )
        return {
            "id": e.id,
            "title": e.title,
            "category": e.category,
            "importance": e.importance,
            "is_all_day": e.is_all_day,
            "start": e.start_datetime,
            "end": e.end_datetime,
            "start_friendly": friendly,
            "location": e.location,
            "people": e.people,
            "color": e.color_label,
            "recurring": e.recurrence_rule is not None,
        }
