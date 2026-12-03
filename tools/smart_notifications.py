"""
Smart Notifications System - Advanced contextual reminders and alerts with conflict detection
"""

import logging
import json
import sqlite3
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple
from pathlib import Path
from enum import Enum
import uuid
import re
import threading
import time

# Set up module logger
logger = logging.getLogger("agent_black.tools.smart_notifications")

class NotificationType(Enum):
    REMINDER = "reminder"
    CONFLICT = "conflict"
    PROACTIVE = "proactive"
    URGENT = "urgent"
    CONTEXTUAL = "contextual"

class Priority(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

class EventType(Enum):
    MEETING = "meeting"
    PERSONAL = "personal"
    TRAVEL = "travel"
    RECREATION = "recreation"
    WORK = "work"
    HEALTH = "health"
    SOCIAL = "social"

class FlexibilityLevel(Enum):
    FIXED = "fixed"
    FLEXIBLE = "flexible"
    MOVABLE = "movable"

class NotificationStatus(Enum):
    PENDING = "pending"
    DELIVERED = "delivered"
    ACKNOWLEDGED = "acknowledged"
    DISMISSED = "dismissed"
    EXPIRED = "expired"

class ScheduleEvent:
    """Represents a scheduled event with conflict detection capabilities"""
    
    def __init__(self, title: str, start_time: datetime, end_time: datetime, 
                 event_type: EventType = EventType.PERSONAL, 
                 priority: Priority = Priority.MEDIUM,
                 flexibility: FlexibilityLevel = FlexibilityLevel.FLEXIBLE,
                 location: str = "", description: str = "", 
                 participants: List[str] = None, created_by: str = "user"):
        self.id = str(uuid.uuid4())
        self.title = title
        self.start_time = start_time
        self.end_time = end_time
        self.event_type = event_type
        self.priority = priority
        self.flexibility = flexibility
        self.location = location
        self.description = description
        self.participants = participants or []
        self.created_by = created_by
        self.created_time = datetime.now()
        self.metadata = {}
    
    def overlaps_with(self, other: 'ScheduleEvent') -> bool:
        """Check if this event overlaps with another event"""
        return (self.start_time < other.end_time and 
                self.end_time > other.start_time)
    
    def get_overlap_duration(self, other: 'ScheduleEvent') -> timedelta:
        """Get the duration of overlap with another event"""
        if not self.overlaps_with(other):
            return timedelta(0)
        
        overlap_start = max(self.start_time, other.start_time)
        overlap_end = min(self.end_time, other.end_time)
        return overlap_end - overlap_start
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert event to dictionary for storage"""
        return {
            'id': self.id,
            'title': self.title,
            'start_time': self.start_time.isoformat(),
            'end_time': self.end_time.isoformat(),
            'event_type': self.event_type.value,
            'priority': self.priority.value,
            'flexibility': self.flexibility.value,
            'location': self.location,
            'description': self.description,
            'participants': self.participants,
            'created_by': self.created_by,
            'created_time': self.created_time.isoformat(),
            'metadata': self.metadata
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ScheduleEvent':
        """Create event from dictionary"""
        event = cls(
            title=data['title'],
            start_time=datetime.fromisoformat(data['start_time']),
            end_time=datetime.fromisoformat(data['end_time']),
            event_type=EventType(data.get('event_type', 'personal')),
            priority=Priority(data.get('priority', 'medium')),
            flexibility=FlexibilityLevel(data.get('flexibility', 'flexible')),
            location=data.get('location', ''),
            description=data.get('description', ''),
            participants=data.get('participants', []),
            created_by=data.get('created_by', 'user')
        )
        event.id = data['id']
        event.created_time = datetime.fromisoformat(data['created_time'])
        event.metadata = data.get('metadata', {})
        return event

class SmartNotification:
    """Represents a smart notification with context and actions"""
    
    def __init__(self, title: str, message: str, 
                 notification_type: NotificationType = NotificationType.REMINDER,
                 priority: Priority = Priority.MEDIUM,
                 scheduled_time: Optional[datetime] = None,
                 context: Dict[str, Any] = None,
                 source_event_ids: List[str] = None):
        self.id = str(uuid.uuid4())
        self.title = title
        self.message = message
        self.notification_type = notification_type
        self.priority = priority
        self.scheduled_time = scheduled_time or datetime.now()
        self.created_time = datetime.now()
        self.context = context or {}
        self.source_event_ids = source_event_ids or []
        self.status = NotificationStatus.PENDING
        self.metadata = {}
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert notification to dictionary for storage"""
        return {
            'id': self.id,
            'title': self.title,
            'message': self.message,
            'notification_type': self.notification_type.value,
            'priority': self.priority.value,
            'scheduled_time': self.scheduled_time.isoformat(),
            'created_time': self.created_time.isoformat(),
            'context': self.context,
            'source_event_ids': self.source_event_ids,
            'status': self.status.value,
            'metadata': self.metadata
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'SmartNotification':
        """Create notification from dictionary"""
        notification = cls(
            title=data['title'],
            message=data['message'],
            notification_type=NotificationType(data.get('notification_type', 'reminder')),
            priority=Priority(data.get('priority', 'medium')),
            scheduled_time=datetime.fromisoformat(data['scheduled_time']),
            context=data.get('context', {}),
            source_event_ids=data.get('source_event_ids', [])
        )
        notification.id = data['id']
        notification.created_time = datetime.fromisoformat(data['created_time'])
        notification.status = NotificationStatus(data.get('status', 'pending'))
        notification.metadata = data.get('metadata', {})
        return notification

class ConflictDetector:
    """Detects and analyzes schedule conflicts"""
    
    def __init__(self):
        self.logger = logging.getLogger("agent_black.tools.smart_notifications.conflict_detector")
    
    def detect_conflicts(self, events: List[ScheduleEvent]) -> List[Tuple[ScheduleEvent, ScheduleEvent]]:
        """Detect conflicts between events"""
        conflicts = []
        
        for i, event1 in enumerate(events):
            for j, event2 in enumerate(events[i+1:], i+1):
                if event1.overlaps_with(event2):
                    conflicts.append((event1, event2))
                    self.logger.info(f"Conflict detected: {event1.title} vs {event2.title}")
        
        return conflicts
    
    def analyze_conflict_severity(self, event1: ScheduleEvent, event2: ScheduleEvent) -> str:
        """Analyze the severity of a conflict"""
        overlap_duration = event1.get_overlap_duration(event2)
        
        # Priority-based severity
        priority_scores = {
            Priority.LOW: 1,
            Priority.MEDIUM: 2,
            Priority.HIGH: 3,
            Priority.CRITICAL: 4
        }
        
        total_priority = priority_scores[event1.priority] + priority_scores[event2.priority]
        
        if overlap_duration >= timedelta(hours=1) and total_priority >= 6:
            return "high"
        elif overlap_duration >= timedelta(minutes=30) and total_priority >= 4:
            return "medium"
        else:
            return "low"
    
    def generate_conflict_notification(self, event1: ScheduleEvent, event2: ScheduleEvent) -> SmartNotification:
        """Generate a conflict notification"""
        severity = self.analyze_conflict_severity(event1, event2)
        
        # Determine which event gets what emoji
        event1_emoji = self._get_event_emoji(event1)
        event2_emoji = self._get_event_emoji(event2)
        
        # Format time string for better readability
        if event1.start_time.date() == datetime.now().date():
            time_str = event1.start_time.strftime("Today %I:%M %p")
        elif event1.start_time.date() == datetime.now().date() + timedelta(days=1):
            time_str = event1.start_time.strftime("Tomorrow %I:%M %p")
        else:
            time_str = event1.start_time.strftime("%B %d, %Y %I:%M %p")
        
        message = f"""🚨 SCHEDULE CONFLICT DETECTED

⏰ Time: {time_str}
{event1_emoji} {event1.event_type.value.title()}: "{event1.title}"
{event2_emoji} {event2.event_type.value.title()}: "{event2.title}"

Tell me what you are going to do"""
        
        priority_map = {
            "high": Priority.CRITICAL,
            "medium": Priority.HIGH,
            "low": Priority.MEDIUM
        }
        
        return SmartNotification(
            title="Schedule Conflict Detected",
            message=message,
            notification_type=NotificationType.CONFLICT,
            priority=priority_map[severity],
            scheduled_time=datetime.now(),
            context={
                "conflict_severity": severity,
                "event1_id": event1.id,
                "event2_id": event2.id,
                "overlap_duration": event1.get_overlap_duration(event2).total_seconds() / 60,
                "conflicting_events": [
                    {
                        "id": event1.id,
                        "title": event1.title,
                        "start_time": event1.start_time.strftime('%Y-%m-%d %I:%M %p'),
                        "event_type": event1.event_type.value
                    },
                    {
                        "id": event2.id,
                        "title": event2.title,
                        "start_time": event2.start_time.strftime('%Y-%m-%d %I:%M %p'),
                        "event_type": event2.event_type.value
                    }
                ]
            },
            source_event_ids=[event1.id, event2.id]
        )
    
    def _get_event_emoji(self, event: ScheduleEvent) -> str:
        """Get appropriate emoji for event type"""
        emoji_map = {
            EventType.MEETING: "📅",
            EventType.PERSONAL: "👤",
            EventType.TRAVEL: "✈️",
            EventType.RECREATION: "🏸",
            EventType.WORK: "💼",
            EventType.HEALTH: "🏥",
            EventType.SOCIAL: "🎉"
        }
        return emoji_map.get(event.event_type, "📌")

class UserBehaviorAnalyzer:
    """Analyzes user behavior patterns for smarter notifications"""
    
    def __init__(self):
        self.logger = logging.getLogger("agent_black.tools.smart_notifications.behavior_analyzer")
        self.behavior_patterns = {}
    
    def analyze_response_patterns(self, user_responses: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Analyze how user typically responds to notifications"""
        if not user_responses:
            return {}
        
        # Analyze response times
        response_times = []
        for response in user_responses:
            if 'response_time' in response:
                response_times.append(response['response_time'])
        
        # Analyze conflict resolution preferences
        resolution_preferences = {}
        for response in user_responses:
            if response.get('type') == 'conflict_resolution':
                action = response.get('action', 'unknown')
                resolution_preferences[action] = resolution_preferences.get(action, 0) + 1
        
        return {
            'avg_response_time': sum(response_times) / len(response_times) if response_times else 0,
            'resolution_preferences': resolution_preferences,
            'total_responses': len(user_responses)
        }
    
    def should_escalate_urgency(self, notification: SmartNotification) -> bool:
        """Determine if notification urgency should be escalated"""
        # Simple escalation logic based on time and priority
        time_since_created = datetime.now() - notification.created_time
        
        if notification.priority == Priority.CRITICAL and time_since_created > timedelta(minutes=5):
            return True
        elif notification.priority == Priority.HIGH and time_since_created > timedelta(minutes=15):
            return True
        
        return False
    
    def should_batch_notification(self, notification: SmartNotification, 
                                 pending_notifications: List[SmartNotification]) -> bool:
        """Determine if notification should be batched with others"""
        # Batch low-priority notifications
        if notification.priority == Priority.LOW:
            low_priority_count = sum(1 for n in pending_notifications if n.priority == Priority.LOW)
            return low_priority_count >= 3
        
        return False

class SmartNotificationEngine:
    """Main engine for smart notifications with conflict detection"""
    
    def __init__(self, config: Dict[str, Any], data_path: Path):
        self.config = config
        self.data_path = data_path
        self.db_path = data_path / "notifications.db"
        self.conflict_detector = ConflictDetector()
        self.behavior_analyzer = UserBehaviorAnalyzer()
        self.logger = logging.getLogger("agent_black.tools.smart_notifications.engine")
        
        # Initialize database
        self._init_database()
        
        # Load existing events and notifications
        self.events = self._load_events()
        self.notifications = self._load_notifications()
        
        self.logger.info("Smart Notification Engine initialized")
    
    def _init_database(self):
        """Initialize SQLite database for notifications and events"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Create events table
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS events (
                        id TEXT PRIMARY KEY,
                        title TEXT NOT NULL,
                        start_time TEXT NOT NULL,
                        end_time TEXT NOT NULL,
                        event_type TEXT NOT NULL,
                        priority TEXT NOT NULL,
                        flexibility TEXT NOT NULL,
                        location TEXT,
                        description TEXT,
                        participants TEXT,
                        created_by TEXT,
                        created_time TEXT,
                        metadata TEXT
                    )
                """)
                
                # Create notifications table
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS notifications (
                        id TEXT PRIMARY KEY,
                        title TEXT NOT NULL,
                        message TEXT NOT NULL,
                        notification_type TEXT NOT NULL,
                        priority TEXT NOT NULL,
                        scheduled_time TEXT NOT NULL,
                        created_time TEXT NOT NULL,
                        context TEXT,
                        source_event_ids TEXT,
                        status TEXT NOT NULL,
                        metadata TEXT
                    )
                """)
                
                # Create user responses table for behavior analysis
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS user_responses (
                        id TEXT PRIMARY KEY,
                        notification_id TEXT,
                        response_text TEXT,
                        response_time REAL,
                        action_taken TEXT,
                        timestamp TEXT,
                        FOREIGN KEY (notification_id) REFERENCES notifications (id)
                    )
                """)
                
                conn.commit()
                self.logger.info("Database initialized successfully")
        except Exception as e:
            self.logger.error(f"Error initializing database: {e}")
    
    def _load_events(self) -> List[ScheduleEvent]:
        """Load events from database"""
        events = []
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM events")
                rows = cursor.fetchall()
                
                for row in rows:
                    event_data = {
                        'id': row[0],
                        'title': row[1],
                        'start_time': row[2],
                        'end_time': row[3],
                        'event_type': row[4],
                        'priority': row[5],
                        'flexibility': row[6],
                        'location': row[7] or '',
                        'description': row[8] or '',
                        'participants': json.loads(row[9]) if row[9] else [],
                        'created_by': row[10],
                        'created_time': row[11],
                        'metadata': json.loads(row[12]) if row[12] else {}
                    }
                    events.append(ScheduleEvent.from_dict(event_data))
                
                self.logger.info(f"Loaded {len(events)} events from database")
        except Exception as e:
            self.logger.error(f"Error loading events: {e}")
        
        return events
    
    def _load_notifications(self) -> List[SmartNotification]:
        """Load notifications from database"""
        notifications = []
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM notifications WHERE status = 'pending'")
                rows = cursor.fetchall()
                
                for row in rows:
                    notification_data = {
                        'id': row[0],
                        'title': row[1],
                        'message': row[2],
                        'notification_type': row[3],
                        'priority': row[4],
                        'scheduled_time': row[5],
                        'created_time': row[6],
                        'context': json.loads(row[7]) if row[7] else {},
                        'source_event_ids': json.loads(row[8]) if row[8] else [],
                        'status': row[9],
                        'metadata': json.loads(row[10]) if row[10] else {}
                    }
                    notifications.append(SmartNotification.from_dict(notification_data))
                
                self.logger.info(f"Loaded {len(notifications)} pending notifications from database")
        except Exception as e:
            self.logger.error(f"Error loading notifications: {e}")
        
        return notifications
    
    def add_event(self, title: str, start_time: datetime, end_time: datetime,
                  event_type: str = "personal", priority: str = "medium",
                  flexibility: str = "flexible", location: str = "",
                  description: str = "", participants: List[str] = None) -> str:
        """Add a new event and check for conflicts"""
        try:
            # Create event
            event = ScheduleEvent(
                title=title,
                start_time=start_time,
                end_time=end_time,
                event_type=EventType(event_type),
                priority=Priority(priority),
                flexibility=FlexibilityLevel(flexibility),
                location=location,
                description=description,
                participants=participants or [],
                created_by="user"
            )
            
            # Check for conflicts with existing events
            conflicts = self.conflict_detector.detect_conflicts([event] + self.events)
            
            # Add event to database
            self._save_event(event)
            self.events.append(event)
            
            # Create conflict notifications if any
            conflict_notifications = []
            for conflict in conflicts:
                if event in conflict:
                    other_event = conflict[0] if conflict[1] == event else conflict[1]
                    notification = self.conflict_detector.generate_conflict_notification(event, other_event)
                    conflict_notifications.append(notification)
                    self._save_notification(notification)
                    self.notifications.append(notification)
            
            self.logger.info(f"Added event: {title} (ID: {event.id})")
            if conflict_notifications:
                self.logger.info(f"Generated {len(conflict_notifications)} conflict notifications")
            
            return event.id
            
        except Exception as e:
            self.logger.error(f"Error adding event: {e}")
            return ""
    
    def _save_event(self, event: ScheduleEvent):
        """Save event to database"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT OR REPLACE INTO events 
                    (id, title, start_time, end_time, event_type, priority, flexibility,
                     location, description, participants, created_by, created_time, metadata)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    event.id, event.title, event.start_time.isoformat(),
                    event.end_time.isoformat(), event.event_type.value,
                    event.priority.value, event.flexibility.value,
                    event.location, event.description,
                    json.dumps(event.participants), event.created_by,
                    event.created_time.isoformat(), json.dumps(event.metadata)
                ))
                conn.commit()
        except Exception as e:
            self.logger.error(f"Error saving event: {e}")
    
    def _save_notification(self, notification: SmartNotification):
        """Save notification to database"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT OR REPLACE INTO notifications 
                    (id, title, message, notification_type, priority, scheduled_time,
                     created_time, context, source_event_ids, status, metadata)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    notification.id, notification.title, notification.message,
                    notification.notification_type.value, notification.priority.value,
                    notification.scheduled_time.isoformat(),
                    notification.created_time.isoformat(),
                    json.dumps(notification.context),
                    json.dumps(notification.source_event_ids),
                    notification.status.value, json.dumps(notification.metadata)
                ))
                conn.commit()
        except Exception as e:
            self.logger.error(f"Error saving notification: {e}")
    
    def get_pending_notifications(self) -> List[SmartNotification]:
        """Get all pending notifications that should be delivered"""
        current_time = datetime.now()
        pending = []
        
        for notification in self.notifications:
            if (notification.status == NotificationStatus.PENDING and
                notification.scheduled_time <= current_time):
                
                # Check if urgency should be escalated
                if self.behavior_analyzer.should_escalate_urgency(notification):
                    notification.priority = Priority.CRITICAL
                    self._save_notification(notification)
                
                pending.append(notification)
        
        # Sort by priority (critical first)
        priority_order = {
            Priority.CRITICAL: 0,
            Priority.HIGH: 1,
            Priority.MEDIUM: 2,
            Priority.LOW: 3
        }
        
        pending.sort(key=lambda n: priority_order[n.priority])
        return pending
    
    def mark_notification_delivered(self, notification_id: str):
        """Mark a notification as delivered"""
        try:
            for notification in self.notifications:
                if notification.id == notification_id:
                    notification.status = NotificationStatus.DELIVERED
                    self._save_notification(notification)
                    break
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE notifications SET status = 'delivered' WHERE id = ?",
                    (notification_id,)
                )
                conn.commit()
        except Exception as e:
            self.logger.error(f"Error marking notification as delivered: {e}")
    
    def record_user_response(self, notification_id: str, response_text: str, action_taken: str = ""):
        """Record user response for behavior analysis"""
        try:
            response_id = str(uuid.uuid4())
            timestamp = datetime.now().isoformat()
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO user_responses 
                    (id, notification_id, response_text, response_time, action_taken, timestamp)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    response_id, notification_id, response_text,
                    0, action_taken, timestamp
                ))
                conn.commit()
            
            # Update notification status
            self.mark_notification_acknowledged(notification_id)
            
        except Exception as e:
            self.logger.error(f"Error recording user response: {e}")
    
    def mark_notification_acknowledged(self, notification_id: str):
        """Mark a notification as acknowledged"""
        try:
            for notification in self.notifications:
                if notification.id == notification_id:
                    notification.status = NotificationStatus.ACKNOWLEDGED
                    self._save_notification(notification)
                    break
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE notifications SET status = 'acknowledged' WHERE id = ?",
                    (notification_id,)
                )
                conn.commit()
        except Exception as e:
            self.logger.error(f"Error marking notification as acknowledged: {e}")
    
    def parse_event_from_text(self, text: str) -> Optional[Dict[str, Any]]:
        """Parse event information from natural language text"""
        try:
            # Common time patterns
            time_patterns = [
                r'(\d{1,2}):(\d{2})\s*(am|pm|AM|PM)',
                r'(\d{1,2})\s*(am|pm|AM|PM)',
                r'at\s+(\d{1,2}):(\d{2})\s*(am|pm|AM|PM)?',
                r'at\s+(\d{1,2})\s*(am|pm|AM|PM)'
            ]
            
            # Common date patterns
            date_patterns = [
                r'today',
                r'tomorrow',
                r'(\d{1,2})/(\d{1,2})',
                r'(\w+)\s+(\d{1,2})',  # "july 8"
                r'(\d{1,2})\s+(\w+)',  # "8 july"
                r'on\s+(\w+)',
                r'next\s+(\w+)'
            ]
            
            # Event type keywords
            event_keywords = {
                'meeting': ['meeting', 'call', 'conference', 'discussion', 'presentation'],
                'personal': ['personal', 'private', 'self'],
                'recreation': ['play', 'game', 'sport', 'badminton', 'tennis', 'football', 'basketball'],
                'work': ['work', 'office', 'project', 'task', 'job'],
                'health': ['doctor', 'appointment', 'medical', 'checkup', 'therapy'],
                'social': ['party', 'dinner', 'lunch', 'coffee', 'hangout', 'meet']
            }
            
            # Extract event type
            event_type = "personal"
            for etype, keywords in event_keywords.items():
                if any(keyword in text.lower() for keyword in keywords):
                    event_type = etype
                    break
            
            # Extract time
            time_match = None
            for pattern in time_patterns:
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    time_match = match
                    break
            
            if not time_match:
                return None
            
            # Extract date (default to today)
            date_match = None
            target_date = datetime.now().date()
            
            for pattern in date_patterns:
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    date_match = match
                    break
            
            if date_match:
                matched_text = date_match.group(0).lower()
                if 'tomorrow' in matched_text:
                    target_date = datetime.now().date() + timedelta(days=1)
                elif 'today' in matched_text:
                    target_date = datetime.now().date()
                else:
                    # Handle month/day patterns
                    groups = date_match.groups()
                    if len(groups) >= 2:
                        # Check if it's "8 july" format (number month)
                        if groups[0] and groups[0].isdigit() and groups[1] and groups[1].isalpha():
                            day = int(groups[0])
                            month_name = groups[1].lower()
                            target_date = self._parse_month_day(month_name, day)
                        # Check if it's "july 8" format (month number)
                        elif groups[0] and groups[0].isalpha() and groups[1] and groups[1].isdigit():
                            month_name = groups[0].lower()
                            day = int(groups[1])
                            target_date = self._parse_month_day(month_name, day)
            
            # Parse time
            groups = time_match.groups()
            hour = int(groups[0])
            minute = 0
            am_pm = None
            
            # Extract minute and AM/PM based on the pattern matched
            if len(groups) >= 2 and groups[1] and groups[1].isdigit():
                minute = int(groups[1])
                # AM/PM is in group 3 for patterns with minute
                if len(groups) >= 3 and groups[2]:
                    am_pm = groups[2].lower()
            elif len(groups) >= 2 and groups[1] and not groups[1].isdigit():
                # AM/PM is in group 2 for patterns without minute
                am_pm = groups[1].lower()
            elif len(groups) >= 3 and groups[2]:
                # Check if group 3 has AM/PM
                am_pm = groups[2].lower()
            
            # Handle AM/PM conversion
            if am_pm:
                if am_pm in ['pm'] and hour != 12:
                    hour += 12
                elif am_pm in ['am'] and hour == 12:
                    hour = 0
            
            # Create datetime objects
            start_datetime = datetime.combine(target_date, datetime.min.time().replace(hour=hour, minute=minute))
            end_datetime = start_datetime + timedelta(hours=1)  # Default 1 hour duration
            
            # Extract title (simple approach)
            title = text.strip()
            if len(title) > 100:
                title = title[:100] + "..."
            
            return {
                'title': title,
                'start_time': start_datetime,
                'end_time': end_datetime,
                'event_type': event_type,
                'priority': 'medium',
                'flexibility': 'flexible'
            }
            
        except Exception as e:
            self.logger.error(f"Error parsing event from text: {e}")
            return None

    def _parse_month_day(self, month_name: str, day: int) -> datetime.date:
        """Parse month name and day to a date object"""
        month_map = {
            'january': 1, 'jan': 1,
            'february': 2, 'feb': 2,
            'march': 3, 'mar': 3,
            'april': 4, 'apr': 4,
            'may': 5,
            'june': 6, 'jun': 6,
            'july': 7, 'jul': 7,
            'august': 8, 'aug': 8,
            'september': 9, 'sep': 9, 'sept': 9,
            'october': 10, 'oct': 10,
            'november': 11, 'nov': 11,
            'december': 12, 'dec': 12
        }
        
        month_num = month_map.get(month_name.lower())
        if not month_num:
            # If month name not found, return today
            return datetime.now().date()
        
        current_year = datetime.now().year
        try:
            target_date = datetime(current_year, month_num, day).date()
            
            # If the date is in the past, assume next year
            if target_date < datetime.now().date():
                target_date = datetime(current_year + 1, month_num, day).date()
            
            return target_date
        except ValueError:
            # Invalid date (e.g., Feb 30), return today
            return datetime.now().date()

    def _delete_event(self, event_id: str):
        """Delete an event from database and memory"""
        try:
            # Remove from database
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM events WHERE id = ?", (event_id,))
                conn.commit()
            
            # Remove from memory
            self.events = [event for event in self.events if event.id != event_id]
            
            self.logger.info(f"Deleted event: {event_id}")
            
        except Exception as e:
            self.logger.error(f"Error deleting event {event_id}: {e}")
            raise

class SmartNotificationTools:
    """Tools for integrating smart notifications with AgentBlack"""
    
    def __init__(self, config: Dict[str, Any], data_path: Path):
        self.config = config
        self.data_path = data_path
        self.engine = SmartNotificationEngine(config, data_path)
        self.logger = logging.getLogger("agent_black.tools.smart_notifications")
        
        # Reference to existing reminder manager for integration
        self.reminder_manager = None
        self.sound_processor = None
        
        self.logger.info("Smart Notification Tools initialized")
        self._stop_event = threading.Event()
        self._checker_thread = None
    
    def start_checker_thread(self):
        """Start the background thread to check for smart notifications"""
        if self._checker_thread and self._checker_thread.is_alive():
            return
        self._stop_event.clear()
        self._checker_thread = threading.Thread(target=self._checker_loop, daemon=True)
        self._checker_thread.start()
        self.logger.info("Smart Notification checker thread started")

    def stop_checker_thread(self):
        """Stop the background checker thread"""
        self._stop_event.set()
        if self._checker_thread and self._checker_thread.is_alive():
            self._checker_thread.join(timeout=2.0)
        self.logger.info("Smart Notification checker thread stopped")

    def _checker_loop(self):
        """Background loop to periodically check and deliver notifications"""
        while not self._stop_event.is_set():
            try:
                self.check_and_deliver_notifications()
            except Exception as e:
                self.logger.error(f"Error in smart notification checker loop: {e}")
            
            # Check every 10 seconds
            time.sleep(10)
    
    def set_reminder_manager(self, reminder_manager):
        """Set reference to existing reminder manager"""
        self.reminder_manager = reminder_manager
    
    def set_sound_processor(self, sound_processor):
        """Set reference to sound processor for stopping notification sounds"""
        self.sound_processor = sound_processor
    
    def add_event_from_text(self, text: str) -> Dict[str, Any]:
        """Add event from natural language text"""
        try:
            event_data = self.engine.parse_event_from_text(text)
            if not event_data:
                return {"error": "Could not parse event information from text"}
            
            event_id = self.engine.add_event(
                title=event_data['title'],
                start_time=event_data['start_time'],
                end_time=event_data['end_time'],
                event_type=event_data['event_type'],
                priority=event_data['priority'],
                flexibility=event_data['flexibility']
            )
            
            if event_id:
                return {
                    "success": True,
                    "event_id": event_id,
                    "message": f"Event added: {event_data['title']}",
                    "event_details": event_data
                }
            else:
                return {"error": "Failed to add event"}
                
        except Exception as e:
            self.logger.error(f"Error adding event from text: {e}")
            return {"error": f"Error adding event: {str(e)}"}
    
    def check_and_deliver_notifications(self) -> List[Dict[str, Any]]:
        """Check for pending notifications and deliver them"""
        try:
            pending_notifications = self.engine.get_pending_notifications()
            delivered_notifications = []
            
            for notification in pending_notifications:
                # Use existing reminder system for delivery
                if self.reminder_manager:
                    # Create a reminder-style notification
                    notification_data = {
                        'id': notification.id,
                        'title': notification.title,
                        'message': notification.message,
                        'type': notification.notification_type.value,
                        'priority': notification.priority.value,
                        'context': notification.context
                    }
                    
                    # Deliver through system notifier
                    notification_data = {
                        'id': notification.id,
                        'type': notification.notification_type.value,
                        'message': notification.message,
                        'play_sound': True,
                        'play_sound_once': True,  # Play sound once, don't loop
                        'priority': notification.priority.value
                    }
                    self.reminder_manager.system_notifier.add_notification(notification_data)
                    
                    delivered_notifications.append(notification_data)
                    self.engine.mark_notification_delivered(notification.id)
                else:
                    # Fallback to simple print (for testing)
                    print(f"\n{notification.title}")
                    print(f"{notification.message}")
                    print("="*50)
                    
                    delivered_notifications.append({
                        'id': notification.id,
                        'title': notification.title,
                        'message': notification.message,
                        'type': notification.notification_type.value,
                        'priority': notification.priority.value
                    })
                    self.engine.mark_notification_delivered(notification.id)
            
            return delivered_notifications
            
        except Exception as e:
            self.logger.error(f"Error checking and delivering notifications: {e}")
            return []
    
    def respond_to_notification(self, notification_id: str, response_text: str) -> Dict[str, Any]:
        """Handle user response to a notification"""
        try:
            # Record the response
            self.engine.record_user_response(notification_id, response_text)
            
            # Simple action parsing (can be enhanced)
            action_taken = "user_response"
            if any(word in response_text.lower() for word in ['cancel', 'delete', 'remove']):
                action_taken = "cancel_event"
            elif any(word in response_text.lower() for word in ['reschedule', 'move', 'change']):
                action_taken = "reschedule_event"
            elif any(word in response_text.lower() for word in ['keep', 'maintain', 'no change']):
                action_taken = "keep_both"
            
            return {
                "success": True,
                "notification_id": notification_id,
                "action_taken": action_taken,
                "message": "Response recorded successfully"
            }
            
        except Exception as e:
            self.logger.error(f"Error handling notification response: {e}")
            return {"error": f"Error handling response: {str(e)}"}
    
    def get_function_declarations(self) -> List[Dict[str, Any]]:
        """Get function declarations for LLM integration"""
        return [
            {
                "name": "smart_notification_add_event",
                "description": "🎯 PRIMARY FUNCTION: Add events to schedule with automatic conflict detection. Use this for ALL scheduling requests (meetings, appointments, activities, etc.) instead of simple reminders. The LLM must calculate the absolute date and time components based on the user's natural language request. IMPORTANT: Always check the response for 'conflicts_detected' field - if true, acknowledge the conflict and inform the user about it in your response.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "title": {
                            "type": "string",
                            "description": "The event title/description"
                        },
                        "year": {
                            "type": "integer",
                            "description": "The year for the event"
                        },
                        "month": {
                            "type": "integer",
                            "description": "The month for the event (1-12)"
                        },
                        "day": {
                            "type": "integer",
                            "description": "The day of the month for the event"
                        },
                        "hour": {
                            "type": "integer",
                            "description": "The hour for the event (0-23)"
                        },
                        "minute": {
                            "type": "integer",
                            "description": "The minute for the event (0-59)"
                        },
                        "second": {
                            "type": "integer",
                            "description": "The second for the event (0-59, default: 0)"
                        },
                        "duration_minutes": {
                            "type": "integer",
                            "description": "Duration of the event in minutes (default: 60)"
                        },
                        "event_type": {
                            "type": "string",
                            "enum": ["meeting", "personal", "recreation", "work", "health", "social", "travel"],
                            "description": "Type of event (default: personal)"
                        },
                        "priority": {
                            "type": "string",
                            "enum": ["low", "medium", "high", "critical"],
                            "description": "Priority level (default: medium)"
                        },
                        "flexibility": {
                            "type": "string",
                            "enum": ["fixed", "flexible", "movable"],
                            "description": "Flexibility level (default: flexible)"
                        },
                        "location": {
                            "type": "string",
                            "description": "Location of the event (optional)"
                        },
                        "description": {
                            "type": "string",
                            "description": "Additional description (optional)"
                        }
                    },
                    "required": ["title", "year", "month", "day", "hour", "minute"]
                }
            },
            {
                "name": "smart_notification_check_notifications",
                "description": "Check for pending notifications and deliver them",
                "parameters": {
                    "type": "object",
                    "properties": {},
                    "required": []
                }
            },
            {
                "name": "smart_notification_respond",
                "description": "Respond to a notification (typically used for conflict resolution)",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "notification_id": {
                            "type": "string",
                            "description": "ID of the notification to respond to"
                        },
                        "response_text": {
                            "type": "string",
                            "description": "User's response to the notification"
                        }
                    },
                    "required": ["notification_id", "response_text"]
                }
            },
            {
                "name": "smart_notification_delete_event",
                "description": "Delete an existing event from the schedule",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "event_query": {
                            "type": "string",
                            "description": "Text to search for the event to delete (can be event title or time)"
                        }
                    },
                    "required": ["event_query"]
                }
            },
            {
                "name": "smart_notification_modify_event",
                "description": "Modify an existing event's time",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "event_query": {
                            "type": "string",
                            "description": "Text to search for the event to modify (can be event title or time)"
                        },
                        "new_time_text": {
                            "type": "string",
                            "description": "New time description (e.g., 'tomorrow at 6pm', 'next Monday at 2pm')"
                        }
                    },
                    "required": ["event_query", "new_time_text"]
                }
            },
            {
                "name": "smart_notification_add_event_from_text",
                "description": "⚠️ LEGACY FUNCTION: Add event from natural language text (fallback option). Use smart_notification_add_event with structured parameters instead.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {
                            "type": "string",
                            "description": "Natural language description of the event"
                        }
                    },
                    "required": ["text"]
                }
            }
        ]
    
    # Function implementations for LLM calls
    def smart_notification_add_event(self, title: str, year: int, month: int, day: int, 
                                    hour: int, minute: int, second: int = 0, 
                                    duration_minutes: int = 60, event_type: str = "personal", 
                                    priority: str = "medium", flexibility: str = "flexible", 
                                    location: str = "", description: str = "") -> Dict[str, Any]:
        """
        🎯 PRIMARY FUNCTION - Add event using smart notifications (preferred over legacy reminders)
        
        The LLM is responsible for calculating the absolute date and time components
        based on the user's natural language request (e.g., "meeting at 5pm", "badminton practice tomorrow").
        
        Args:
            title: The event title/description
            year: The year for the event
            month: The month for the event (1-12)
            day: The day of the month for the event
            hour: The hour for the event (0-23)
            minute: The minute for the event (0-59)
            second: The second for the event (0-59)
            duration_minutes: Duration of the event in minutes (default: 60)
            event_type: Type of event ("meeting", "personal", "recreation", "work", "health", "social")
            priority: Priority level ("low", "medium", "high", "critical")
            flexibility: Flexibility level ("fixed", "flexible", "movable")
            location: Location of the event
            description: Additional description
            
        Returns:
            Dictionary with operation status and event details if successful
        """
        try:
            # Create datetime objects from LLM-provided components
            start_datetime = datetime(int(year), int(month), int(day), int(hour), int(minute), int(second))
            end_datetime = start_datetime + timedelta(minutes=int(duration_minutes))
            
            # Add event to the system
            event_id = self.engine.add_event(
                title=title,
                start_time=start_datetime,
                end_time=end_datetime,
                event_type=event_type,
                priority=priority,
                flexibility=flexibility,
                location=location,
                description=description
            )
            
            if event_id:
                # Check if any conflicts were detected
                conflicts_detected = []
                pending_notifications = self.engine.get_pending_notifications()
                for notification in pending_notifications:
                    if (notification.notification_type.value == "conflict" and 
                        event_id in notification.source_event_ids):
                        conflicts_detected.append({
                            "notification_id": notification.id,
                            "message": notification.message,
                            "conflicting_events": notification.context.get("conflicting_events", [])
                        })
                
                response = {
                    "success": True,
                    "event_id": event_id,
                    "message": f"Event added: {title}",
                    "event_details": {
                        "title": title,
                        "start_time": start_datetime.strftime('%Y-%m-%d %I:%M:%S %p'),
                        "end_time": end_datetime.strftime('%Y-%m-%d %I:%M:%S %p'),
                        "event_type": event_type,
                        "priority": priority,
                        "flexibility": flexibility
                    }
                }
                
                # Add conflict information if any conflicts detected
                if conflicts_detected:
                    response["conflicts_detected"] = True
                    response["conflict_count"] = len(conflicts_detected)
                    response["conflict_details"] = conflicts_detected
                    response["message"] = f"Event added: {title} - ⚠️ CONFLICT DETECTED with existing events"
                
                return response
            else:
                return {"error": "Failed to add event"}
                
        except ValueError as e:
            return {"error": f"Invalid date/time components: {str(e)}"}
        except Exception as e:
            self.logger.error(f"Error adding event: {e}")
            return {"error": f"Error adding event: {str(e)}"}
    
    def smart_notification_add_event_from_text(self, text: str) -> Dict[str, Any]:
        """⚠️ LEGACY FUNCTION - Use structured parameters instead (smart_notification_add_event)"""
        return self.add_event_from_text(text)
    
    def smart_notification_check_notifications(self) -> Dict[str, Any]:
        """Check notifications - wrapper for LLM calls"""
        notifications = self.check_and_deliver_notifications()
        return {
            "success": True,
            "notifications_count": len(notifications),
            "notifications": notifications
        }
    
    def smart_notification_respond(self, notification_id: str, response_text: str) -> Dict[str, Any]:
        """Respond to notification - wrapper for LLM calls"""
        return self.respond_to_notification(notification_id, response_text)
    
    def smart_notification_delete_event(self, event_query: str) -> Dict[str, Any]:
        """Delete event - wrapper for LLM calls"""
        return self.delete_event(event_query)
    
    def smart_notification_modify_event(self, event_query: str, new_time_text: str) -> Dict[str, Any]:
        """Modify event - wrapper for LLM calls"""
        return self.modify_event_time(event_query, new_time_text)

    def delete_event(self, event_query: str) -> Dict[str, Any]:
        """Delete an event by searching for it"""
        try:
            # Search for events matching the query
            matching_events = []
            for event in self.engine.events:
                if (event_query.lower() in event.title.lower() or 
                    event_query.lower() in str(event.start_time).lower()):
                    matching_events.append(event)
            
            if not matching_events:
                return {"error": f"No events found matching '{event_query}'"}
            
            if len(matching_events) > 1:
                event_list = "\n".join([f"- {event.title} at {event.start_time.strftime('%Y-%m-%d %I:%M %p')}" for event in matching_events])
                return {"error": f"Multiple events found. Please be more specific:\n{event_list}"}
            
            # Delete the single matching event
            event_to_delete = matching_events[0]
            self.engine._delete_event(event_to_delete.id)
            
            return {
                "success": True,
                "message": f"Deleted event: {event_to_delete.title}",
                "deleted_event": {
                    "title": event_to_delete.title,
                    "time": event_to_delete.start_time.strftime('%Y-%m-%d %I:%M %p')
                }
            }
            
        except Exception as e:
            self.logger.error(f"Error deleting event: {e}")
            return {"error": f"Error deleting event: {str(e)}"}
    
    def modify_event_time(self, event_query: str, new_time_text: str) -> Dict[str, Any]:
        """Modify an event's time"""
        try:
            # Find the event to modify
            matching_events = []
            for event in self.engine.events:
                if (event_query.lower() in event.title.lower() or 
                    event_query.lower() in str(event.start_time).lower()):
                    matching_events.append(event)
            
            if not matching_events:
                return {"error": f"No events found matching '{event_query}'"}
            
            if len(matching_events) > 1:
                event_list = "\n".join([f"- {event.title} at {event.start_time.strftime('%Y-%m-%d %I:%M %p')}" for event in matching_events])
                return {"error": f"Multiple events found. Please be more specific:\n{event_list}"}
            
            # Parse the new time
            new_event_data = self.engine.parse_event_from_text(f"event {new_time_text}")
            if not new_event_data:
                return {"error": f"Could not parse new time '{new_time_text}'"}
            
            # Update the event
            event_to_modify = matching_events[0]
            old_time = event_to_modify.start_time.strftime('%Y-%m-%d %I:%M %p')
            
            # Delete old event and create new one
            self.engine._delete_event(event_to_modify.id)
            
            # Dismiss any conflict notifications related to this event
            self._dismiss_conflict_notifications(event_to_modify.id)
            
            # Create new event with updated time
            new_event_id = self.engine.add_event(
                title=event_to_modify.title,
                start_time=new_event_data['start_time'],
                end_time=new_event_data['end_time'],
                event_type=event_to_modify.event_type.value,
                priority=event_to_modify.priority.value,
                flexibility=event_to_modify.flexibility.value
            )
            
            if new_event_id:
                return {
                    "success": True,
                    "message": f"Modified '{event_to_modify.title}' from {old_time} to {new_event_data['start_time'].strftime('%Y-%m-%d %I:%M %p')}",
                    "modified_event": {
                        "title": event_to_modify.title,
                        "old_time": old_time,
                        "new_time": new_event_data['start_time'].strftime('%Y-%m-%d %I:%M %p')
                    }
                }
            else:
                return {"error": "Failed to create modified event"}
                
        except Exception as e:
            self.logger.error(f"Error modifying event: {e}")
            return {"error": f"Error modifying event: {str(e)}"}
    
    def _dismiss_conflict_notifications(self, event_id: str):
        """Dismiss all conflict notifications related to a specific event"""
        try:
            notifications_to_dismiss = []
            
            # Find all conflict notifications related to this event
            for notification in self.engine.notifications:
                if (notification.notification_type == NotificationType.CONFLICT and 
                    notification.status == NotificationStatus.PENDING and
                    event_id in notification.source_event_ids):
                    notifications_to_dismiss.append(notification)
            
            # Dismiss the notifications
            for notification in notifications_to_dismiss:
                notification.status = NotificationStatus.DISMISSED
                self.engine._save_notification(notification)
                self.logger.info(f"Auto-dismissed conflict notification: {notification.id}")
            
            # If we dismissed any notifications, stop the sound
            if notifications_to_dismiss and hasattr(self, 'sound_processor') and self.sound_processor:
                self.sound_processor.stop_notification_loop()
                self.logger.info("Stopped notification sound due to conflict resolution")
                
        except Exception as e:
            self.logger.error(f"Error dismissing conflict notifications: {e}")
