import React, { useState, useEffect, useRef } from 'react';

// Timezone-safe local ISO 8601 parser
const parseLocalISOString = (val) => {
  if (!val) return null;
  if (val instanceof Date) return val;
  const [datePart, timePart] = val.split('T');
  const [yr, mo, dy] = datePart.split('-').map(Number);
  const date = new Date(yr, mo - 1, dy);
  if (timePart) {
    const timeClean = timePart.split(/[Z+-]/)[0];
    const parts = timeClean.split(':').map(Number);
    const hr = parts[0] || 0;
    const min = parts[1] || 0;
    const sec = parts[2] || 0;
    date.setHours(hr, min, sec, 0);
  } else {
    date.setHours(0, 0, 0, 0);
  }
  return date;
};

// Help helper for category colors and names
const CATEGORIES = [
  { id: 'meeting', name: 'Meeting', color: '#4285f4', class: 'meeting' },
  { id: 'deadline', name: 'Deadline', color: '#ea4335', class: 'deadline' },
  { id: 'birthday', name: 'Birthday', color: '#ff69b4', class: 'birthday' },
  { id: 'travel', name: 'Travel', color: '#34a853', class: 'travel' },
  { id: 'health', name: 'Health', color: '#ff6d00', class: 'health' },
  { id: 'personal', name: 'Personal', color: '#8e24aa', class: 'personal' },
  { id: 'social', name: 'Social', color: '#00acc1', class: 'social' },
  { id: 'holiday', name: 'Holiday', color: '#f4511e', class: 'holiday' },
  { id: 'workout', name: 'Workout', color: '#43a047', class: 'workout' },
  { id: 'work', name: 'Work', color: '#1a73e8', class: 'work' },
  { id: 'other', name: 'Other', color: '#757575', class: 'other' }
];

export default function CalendarApp({ calendarEvents = [], fetchCalendar, apiHost, ABIcon }) {
  const [viewMode, setViewMode] = useState('month'); // 'month' | 'week' | 'day' | 'agenda'
  const [currentDate, setCurrentDate] = useState(new Date());
  const [miniCalDate, setMiniCalDate] = useState(new Date());
  const [selectedCategories, setSelectedCategories] = useState(CATEGORIES.map(c => c.id));
  const [searchQuery, setSearchQuery] = useState('');

  // Sync mini calendar displayed month when currentDate changes
  useEffect(() => {
    setMiniCalDate(currentDate);
  }, [currentDate]);
  
  // Event details & overlays
  const [selectedEventId, setSelectedEventId] = useState(null);
  const [detailedEvent, setDetailedEvent] = useState(null);
  
  // Modals
  const [showAddModal, setShowAddModal] = useState(false);
  const [showEditModal, setShowEditModal] = useState(false);
  
  // Form state
  const initialFormState = {
    title: '',
    category: 'meeting',
    importance: 'normal',
    startDate: '',
    startTime: '10:00',
    endDate: '',
    endTime: '11:00',
    isAllDay: false,
    location: '',
    description: '',
    people: '',
    recurrence: {
      freq: 'none', // none, daily, weekly, monthly, yearly
      interval: 1,
      endType: 'never', // never, until_date, after_count
      untilDate: '',
      maxOccurrences: 10
    }
  };
  
  const [formState, setFormState] = useState(initialFormState);
  const [formConflicts, setFormConflicts] = useState([]);

  // Fetch full event details (including alerts) when selectedEventId changes
  useEffect(() => {
    if (selectedEventId) {
      fetchEventDetails(selectedEventId);
    } else {
      setDetailedEvent(null);
    }
  }, [selectedEventId, calendarEvents]);

  // Set default dates in form when opening Add Modal
  const openAddModalWithDate = (dateObj = currentDate) => {
    const yyyy = dateObj.getFullYear();
    const mm = String(dateObj.getMonth() + 1).padStart(2, '0');
    const dd = String(dateObj.getDate()).padStart(2, '0');
    const dateStr = `${yyyy}-${mm}-${dd}`;
    
    setFormState({
      ...initialFormState,
      startDate: dateStr,
      endDate: dateStr
    });
    setFormConflicts([]);
    setShowAddModal(true);
  };

  // Check conflicts in real-time when form start/end dates/times change
  useEffect(() => {
    if ((showAddModal || showEditModal) && formState.startDate && formState.startTime) {
      detectConflictsForForm();
    }
  }, [formState.startDate, formState.startTime, formState.endDate, formState.endTime, formState.isAllDay, showAddModal, showEditModal]);

  const detectConflictsForForm = () => {
    if (!formState.startDate) return;
    
    const startDt = parseLocalISOString(`${formState.startDate}T${formState.startTime}`);
    let endDt;
    if (formState.endDate && formState.endTime) {
      endDt = parseLocalISOString(`${formState.endDate}T${formState.endTime}`);
    } else {
      endDt = new Date(startDt.getTime() + 60 * 60 * 1000);
    }

    const overlap = calendarEvents.filter(e => {
      // Exclude self if editing
      if (showEditModal && e.id === detailedEvent?.id) return false;
      if (e.is_all_day) return false; // ignore all day conflicts
      
      const eStart = parseLocalISOString(e.start);
      const eEnd = parseLocalISOString(e.end);
      
      return eStart < endDt && eEnd > startDt;
    });

    setFormConflicts(overlap);
  };

  const fetchEventDetails = async (id) => {
    try {
      const res = await fetch(`${apiHost}/api/calendar/${id}`);
      if (res.ok) {
        const data = await res.json();
        setDetailedEvent(data);
      }
    } catch (e) {
      console.error("Error fetching event details:", e);
    }
  };

  const handleAddEventSubmit = async (e) => {
    e.preventDefault();
    if (!formState.title.trim()) return;

    try {
      const startParts = formState.startDate.split('-');
      const startHour = parseInt(formState.startTime.split(':')[0]);
      const startMin = parseInt(formState.startTime.split(':')[1]);

      let endParts = formState.endDate ? formState.endDate.split('-') : startParts;
      let endHour = parseInt(formState.endTime.split(':')[0]);
      let endMin = parseInt(formState.endTime.split(':')[1]);

      const payload = {
        title: formState.title,
        category: formState.category,
        importance: formState.importance,
        start_year: parseInt(startParts[0]),
        start_month: parseInt(startParts[1]),
        start_day: parseInt(startParts[2]),
        start_hour: startHour,
        start_minute: startMin,
        end_year: parseInt(endParts[0]),
        end_month: parseInt(endParts[1]),
        end_day: parseInt(endParts[2]),
        end_hour: endHour,
        end_minute: endMin,
        is_all_day: formState.isAllDay,
        location: formState.location,
        description: formState.description,
        people: formState.people ? formState.people.split(',').map(p => p.trim()).filter(Boolean) : []
      };

      if (formState.recurrence.freq !== 'none') {
        const rule = {
          freq: formState.recurrence.freq,
          interval: parseInt(formState.recurrence.interval) || 1,
          end_type: formState.recurrence.endType
        };
        if (formState.recurrence.endType === 'until_date' && formState.recurrence.untilDate) {
          rule.until_date = formState.recurrence.untilDate;
        } else if (formState.recurrence.endType === 'after_count') {
          rule.max_occurrences = parseInt(formState.recurrence.maxOccurrences) || 10;
        }
        payload.recurrence_rule = rule;
      }

      const res = await fetch(`${apiHost}/api/calendar`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });

      if (res.ok) {
        fetchCalendar();
        setShowAddModal(false);
        setFormState(initialFormState);
      }
    } catch (err) {
      console.error(err);
    }
  };

  const handleEditEventSubmit = async (e) => {
    e.preventDefault();
    if (!formState.title.trim() || !detailedEvent) return;

    try {
      const startParts = formState.startDate.split('-');
      const startHour = parseInt(formState.startTime.split(':')[0]);
      const startMin = parseInt(formState.startTime.split(':')[1]);

      let endParts = formState.endDate ? formState.endDate.split('-') : startParts;
      let endHour = parseInt(formState.endTime.split(':')[0]);
      let endMin = parseInt(formState.endTime.split(':')[1]);

      const payload = {
        title: formState.title,
        category: formState.category,
        importance: formState.importance,
        start_year: parseInt(startParts[0]),
        start_month: parseInt(startParts[1]),
        start_day: parseInt(startParts[2]),
        start_hour: startHour,
        start_minute: startMin,
        end_year: parseInt(endParts[0]),
        end_month: parseInt(endParts[1]),
        end_day: parseInt(endParts[2]),
        end_hour: endHour,
        end_minute: endMin,
        is_all_day: formState.isAllDay,
        location: formState.location,
        description: formState.description,
        people: formState.people ? formState.people.split(',').map(p => p.trim()).filter(Boolean) : []
      };

      if (formState.recurrence.freq !== 'none') {
        const rule = {
          freq: formState.recurrence.freq,
          interval: parseInt(formState.recurrence.interval) || 1,
          end_type: formState.recurrence.endType
        };
        if (formState.recurrence.endType === 'until_date' && formState.recurrence.untilDate) {
          rule.until_date = formState.recurrence.untilDate;
        } else if (formState.recurrence.endType === 'after_count') {
          rule.max_occurrences = parseInt(formState.recurrence.maxOccurrences) || 10;
        }
        payload.recurrence_rule = rule;
      }

      const res = await fetch(`${apiHost}/api/calendar/${detailedEvent.id}/edit`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });

      if (res.ok) {
        fetchCalendar();
        setShowEditModal(false);
        setSelectedEventId(null);
      }
    } catch (err) {
      console.error(err);
    }
  };

  const handleDeleteEvent = async (id) => {
    if (!window.confirm("Are you sure you want to delete this event? This will cancel all its alert chains.")) return;
    try {
      const res = await fetch(`${apiHost}/api/calendar/${id}`, {
        method: 'DELETE'
      });
      if (res.ok) {
        fetchCalendar();
        setSelectedEventId(null);
      }
    } catch (e) {
      console.error("Error deleting event:", e);
    }
  };

  const openEditModal = () => {
    if (!detailedEvent) return;
    
    // Parse ISO dates
    const start = parseLocalISOString(detailedEvent.start);
    const end = parseLocalISOString(detailedEvent.end);
    
    const getFormattedDate = (d) => {
      const y = d.getFullYear();
      const m = String(d.getMonth() + 1).padStart(2, '0');
      const day = String(d.getDate()).padStart(2, '0');
      return `${y}-${m}-${day}`;
    };
    const getFormattedTime = (d) => {
      const h = String(d.getHours()).padStart(2, '0');
      const m = String(d.getMinutes()).padStart(2, '0');
      return `${h}:${m}`;
    };

    const rec = detailedEvent.recurrence || {};

    setFormState({
      title: detailedEvent.title,
      category: detailedEvent.category,
      importance: detailedEvent.importance || 'normal',
      startDate: getFormattedDate(start),
      startTime: getFormattedTime(start),
      endDate: getFormattedDate(end),
      endTime: getFormattedTime(end),
      isAllDay: detailedEvent.is_all_day,
      location: detailedEvent.location || '',
      description: detailedEvent.description || '',
      people: detailedEvent.people ? detailedEvent.people.join(', ') : '',
      recurrence: {
        freq: rec.freq || 'none',
        interval: rec.interval || 1,
        endType: rec.end_type || 'never',
        untilDate: rec.until_date || '',
        maxOccurrences: rec.max_occurrences || 10
      }
    });

    setFormConflicts([]);
    setShowEditModal(true);
  };

  // Navigations
  const handlePrev = () => {
    setCurrentDate(prev => {
      const d = new Date(prev);
      if (viewMode === 'month') d.setMonth(d.getMonth() - 1);
      else if (viewMode === 'week') d.setDate(d.getDate() - 7);
      else if (viewMode === 'day') d.setDate(d.getDate() - 1);
      return d;
    });
  };

  const handleNext = () => {
    setCurrentDate(prev => {
      const d = new Date(prev);
      if (viewMode === 'month') d.setMonth(d.getMonth() + 1);
      else if (viewMode === 'week') d.setDate(d.getDate() + 7);
      else if (viewMode === 'day') d.setDate(d.getDate() + 1);
      return d;
    });
  };

  const handleToday = () => {
    setCurrentDate(new Date());
  };

  const handleMiniCalPrev = () => {
    setMiniCalDate(prev => {
      const d = new Date(prev);
      d.setMonth(d.getMonth() - 1);
      return d;
    });
  };

  const handleMiniCalNext = () => {
    setMiniCalDate(prev => {
      const d = new Date(prev);
      d.setMonth(d.getMonth() + 1);
      return d;
    });
  };

  // Category selection toggle
  const toggleCategory = (catId) => {
    setSelectedCategories(prev =>
      prev.includes(catId) ? prev.filter(c => c !== catId) : [...prev, catId]
    );
  };

  // Filtering Events
  const filteredEvents = calendarEvents.filter(e => {
    if (!selectedCategories.includes(e.category)) return false;
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      const titleMatch = e.title?.toLowerCase().includes(q);
      const descMatch = e.description?.toLowerCase().includes(q);
      const locMatch = e.location?.toLowerCase().includes(q);
      return titleMatch || descMatch || locMatch;
    }
    return true;
  });

  // Calculate Month Grid
  const getMonthCells = (refDate = currentDate) => {
    const year = refDate.getFullYear();
    const month = refDate.getMonth();
    const firstDayIdx = new Date(year, month, 1).getDay();
    const prevMonthDays = new Date(year, month, 0).getDate();
    const cells = [];

    // Prev month days
    for (let i = firstDayIdx - 1; i >= 0; i--) {
      cells.push({ day: prevMonthDays - i, date: new Date(year, month - 1, prevMonthDays - i), isCurrentMonth: false });
    }
    // Current month days
    const daysInMonth = new Date(year, month + 1, 0).getDate();
    for (let i = 1; i <= daysInMonth; i++) {
      cells.push({ day: i, date: new Date(year, month, i), isCurrentMonth: true });
    }
    // Next month days
    const totalCells = 42;
    const nextDaysCount = totalCells - cells.length;
    for (let i = 1; i <= nextDaysCount; i++) {
      cells.push({ day: i, date: new Date(year, month + 1, i), isCurrentMonth: false });
    }
    return cells;
  };

  // Calculate Week Grid Dates
  const getWeekDays = () => {
    const startOfWeek = new Date(currentDate);
    const day = currentDate.getDay();
    // Offset to Sunday
    startOfWeek.setDate(currentDate.getDate() - day);
    
    const days = [];
    for (let i = 0; i < 7; i++) {
      const d = new Date(startOfWeek);
      d.setDate(startOfWeek.getDate() + i);
      days.push(d);
    }
    return days;
  };

  // Helper: check if two dates are same calendar day
  const isSameDay = (d1, d2) => {
    return d1.getFullYear() === d2.getFullYear() &&
           d1.getMonth() === d2.getMonth() &&
           d1.getDate() === d2.getDate();
  };

  const isDateBetween = (targetDate, startIso, endIso, isAllDay) => {
    const start = parseLocalISOString(startIso);
    const end = parseLocalISOString(endIso);
    if (!start || !end) return false;

    // Zero out hours, minutes, seconds, milliseconds to compare date-only
    const targetTime = new Date(targetDate.getFullYear(), targetDate.getMonth(), targetDate.getDate()).getTime();
    const startTime = new Date(start.getFullYear(), start.getMonth(), start.getDate()).getTime();
    const endTime = new Date(end.getFullYear(), end.getMonth(), end.getDate()).getTime();

    if (isAllDay) {
      return targetTime >= startTime && targetTime <= endTime;
    }

    // For timed events:
    // If it's on the same day:
    if (startTime === endTime) {
      return targetTime === startTime;
    }

    // If it spans multiple days:
    // It is active on targetDate if targetDate is between start and end.
    // However, if it ends exactly at midnight (00:00) on day X, it doesn't count as active on day X.
    const actualEnd = parseLocalISOString(endIso);
    const isMidnight = actualEnd.getHours() === 0 && actualEnd.getMinutes() === 0 && actualEnd.getSeconds() === 0;

    let adjustedEndTime = endTime;
    if (isMidnight) {
      adjustedEndTime = endTime - 24 * 60 * 60 * 1000;
    }

    return targetTime >= startTime && targetTime <= adjustedEndTime;
  };

  const isMultiDayOrAllDay = (event) => {
    if (event.is_all_day) return true;
    const start = parseLocalISOString(event.start);
    const end = parseLocalISOString(event.end);
    if (!start || !end) return false;
    return !isSameDay(start, end);
  };

  const getLocalDateString = (isoStr) => {
    const d = parseLocalISOString(isoStr);
    if (!d) return '';
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    return `${y}-${m}-${day}`;
  };

  const getEventsForDay = (dayDate) => {
    return filteredEvents.filter(e => isDateBetween(dayDate, e.start, e.end, e.is_all_day));
  };

  const getTimedEventsWithLayout = (events) => {
    if (!events || events.length === 0) return [];
    
    // Sort events by start time, and then by end time
    const sorted = [...events].sort((a, b) => {
      const aStart = parseLocalISOString(a.start).getTime();
      const bStart = parseLocalISOString(b.start).getTime();
      if (aStart !== bStart) {
        return aStart - bStart;
      }
      const aEnd = parseLocalISOString(a.end).getTime();
      const bEnd = parseLocalISOString(b.end).getTime();
      return aEnd - bEnd;
    });

    const clusters = [];
    let currentCluster = [];
    let clusterMaxEnd = 0;

    for (const event of sorted) {
      const start = parseLocalISOString(event.start).getTime();
      const end = parseLocalISOString(event.end).getTime();

      if (currentCluster.length === 0) {
        currentCluster.push(event);
        clusterMaxEnd = end;
      } else if (start < clusterMaxEnd) {
        currentCluster.push(event);
        clusterMaxEnd = Math.max(clusterMaxEnd, end);
      } else {
        clusters.push(currentCluster);
        currentCluster = [event];
        clusterMaxEnd = end;
      }
    }
    if (currentCluster.length > 0) {
      clusters.push(currentCluster);
    }

    const result = [];

    for (const cluster of clusters) {
      const columns = []; // will store the last end time of events in each column

      // Step 1: Assign columns to each event in this cluster
      const eventCols = [];
      for (const event of cluster) {
        const start = parseLocalISOString(event.start).getTime();
        const end = parseLocalISOString(event.end).getTime();

        let colIdx = 0;
        while (colIdx < columns.length) {
          if (columns[colIdx] <= start) {
            break;
          }
          colIdx++;
        }
        
        columns[colIdx] = end;
        eventCols.push({ event, colIdx });
      }

      const totalCols = columns.length;

      // Step 2: Add to result with layout properties
      for (const item of eventCols) {
        result.push({
          ...item.event,
          _colIdx: item.colIdx,
          _totalCols: totalCols
        });
      }
    }

    return result;
  };

  // Hourly grid helper: position event absolutely
  const getHourlyEventStyle = (event) => {
    const start = parseLocalISOString(event.start);
    const end = parseLocalISOString(event.end);
    
    const startMinutes = start.getHours() * 60 + start.getMinutes();
    const endMinutes = end.getHours() * 60 + end.getMinutes();
    const duration = Math.max(30, endMinutes - startMinutes); // minimum 30 minutes visual

    const top = (startMinutes / 60) * 80; // 80px per hour
    const height = (duration / 60) * 80;

    const colIdx = event._colIdx !== undefined ? event._colIdx : 0;
    const totalCols = event._totalCols !== undefined ? event._totalCols : 1;

    const width = `calc((100% - 8px) / ${totalCols})`;
    const left = `calc(4px + ${colIdx} * (100% - 8px) / ${totalCols})`;

    return {
      top: `${top}px`,
      height: `${height}px`,
      width: width,
      left: left,
      right: 'auto'
    };
  };

  const handleHourlyColumnDoubleClick = (dayDate, e) => {
    if (e.target !== e.currentTarget) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const clickY = e.clientY - rect.top;
    const hourHeight = 80; // matches CSS height
    const clickedHour = Math.floor(clickY / hourHeight);

    const yyyy = dayDate.getFullYear();
    const mm = String(dayDate.getMonth() + 1).padStart(2, '0');
    const dd = String(dayDate.getDate()).padStart(2, '0');
    const dateStr = `${yyyy}-${mm}-${dd}`;
    const startHourStr = String(clickedHour).padStart(2, '0');
    const endHourStr = String(Math.min(23, clickedHour + 1)).padStart(2, '0');

    setFormState({
      ...initialFormState,
      startDate: dateStr,
      endDate: dateStr,
      startTime: `${startHourStr}:00`,
      endTime: `${endHourStr}:00`
    });
    setFormConflicts([]);
    setShowAddModal(true);
  };

  // Category helper name/color mapper
  const getCategoryTheme = (catId) => {
    const cat = CATEGORIES.find(c => c.id === catId);
    return cat ? `cal-cat-${cat.class}` : 'cal-cat-other';
  };

  const getCategoryDotTheme = (catId) => {
    const cat = CATEGORIES.find(c => c.id === catId);
    return cat ? `cal-dot-${cat.class}` : 'cal-dot-other';
  };

  const getCategoryColor = (catId) => {
    const cat = CATEGORIES.find(c => c.id === catId);
    return cat ? cat.color : '#757575';
  };

  // Format Time (e.g. "2026-06-11T18:24:18" -> "18:24" / "6:24 PM")
  const formatTimeFriendly = (isoStr) => {
    if (!isoStr) return '';
    const d = parseLocalISOString(isoStr);
    return d.toLocaleTimeString('default', { hour: '2-digit', minute: '2-digit' });
  };

  const formatDateFriendly = (isoStr) => {
    if (!isoStr) return '';
    const d = parseLocalISOString(isoStr);
    return d.toLocaleDateString('default', { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' });
  };

  // Search categories counts
  const getCategoryCount = (catId) => {
    return calendarEvents.filter(e => e.category === catId).length;
  };

  // Hourly Day label generator
  const hourLabels = Array.from({ length: 24 }, (_, i) => {
    const ampm = i >= 12 ? 'PM' : 'AM';
    const h = i % 12 === 0 ? 12 : i % 12;
    return `${h} ${ampm}`;
  });

  return (
    <div className="calendar-container">
      {/* Sidebar Panel */}
      <aside className="calendar-sidebar">
        {/* New Event Button */}
        <button 
          onClick={() => openAddModalWithDate()}
          className="btn btn-primary" 
          style={{ width: '100%', padding: '10px', borderRadius: '12px', fontSize: '0.9rem', fontWeight: '700', letterSpacing: '0.2px', gap: '8px', display: 'flex', alignItems: 'center', justifyContent: 'center' }}
        >
          <ABIcon name="calendar" size={16} /> New Event
        </button>

        {/* Search */}
        <div className="calendar-sidebar-section">
          <div className="calendar-sidebar-title">
            <ABIcon name="search" size={12} /> Search events
          </div>
          <div className="calendar-search-capsule">
            <ABIcon name="search" size={14} style={{ opacity: 0.5 }} />
            <input 
              type="text" 
              placeholder="Filter by title..."
              value={searchQuery}
              onChange={e => setSearchQuery(e.target.value)}
              className="calendar-search-input"
            />
            {searchQuery && (
              <button 
                onClick={() => setSearchQuery('')} 
                style={{ background: 'transparent', border: 'none', color: 'var(--text-muted)', cursor: 'pointer' }}
              >
                ✕
              </button>
            )}
          </div>
        </div>

        {/* Mini Calendar Date Picker */}
        <div className="calendar-sidebar-section">
          <div className="calendar-sidebar-title">
            <ABIcon name="time" size={12} /> Date selector
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.78rem', marginBottom: '6px' }}>
            <strong>{miniCalDate.toLocaleString('default', { month: 'short', year: 'numeric' })}</strong>
            <div style={{ display: 'flex', gap: '4px' }}>
              <button onClick={handleMiniCalPrev} style={{ background: 'transparent', border: 'none', color: '#fff', cursor: 'pointer', padding: '2px 6px' }}>&lt;</button>
              <button onClick={handleMiniCalNext} style={{ background: 'transparent', border: 'none', color: '#fff', cursor: 'pointer', padding: '2px 6px' }}>&gt;</button>
            </div>
          </div>
          <div className="mini-cal-grid">
            {['S', 'M', 'T', 'W', 'T', 'F', 'S'].map((day, i) => (
              <div key={i} className="mini-cal-header-cell">{day}</div>
            ))}
            {getMonthCells(miniCalDate).map((cell, idx) => {
              const isCellSelected = isSameDay(cell.date, currentDate);
              const isCellToday = isSameDay(cell.date, new Date());
              return (
                <div 
                  key={idx}
                  onClick={() => setCurrentDate(cell.date)}
                  className={`mini-cal-day-cell ${!cell.isCurrentMonth ? 'other-month' : ''} ${isCellSelected ? 'selected' : ''} ${isCellToday && !isCellSelected ? 'today' : ''}`}
                >
                  {cell.day}
                </div>
              );
            })}
          </div>
        </div>

        {/* Filter categories */}
        <div className="calendar-sidebar-section">
          <div className="calendar-sidebar-title">
            <ABIcon name="check" size={12} /> Calendars
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
            {CATEGORIES.map(cat => {
              const isChecked = selectedCategories.includes(cat.id);
              const count = getCategoryCount(cat.id);
              return (
                <label 
                  key={cat.id} 
                  className="calendar-filter-item"
                  onClick={() => toggleCategory(cat.id)}
                >
                  <div className="calendar-filter-label">
                    <span 
                      className="calendar-filter-color-dot" 
                      style={{ 
                        backgroundColor: cat.color,
                        boxShadow: isChecked ? `0 0 6px ${cat.color}` : 'none',
                        border: isChecked ? 'none' : '1px solid rgba(255, 255, 255, 0.4)'
                      }}
                    ></span>
                    <span style={{ opacity: isChecked ? 1 : 0.65, textDecoration: isChecked ? 'none' : 'line-through' }}>
                      {cat.name}
                    </span>
                  </div>
                  {count > 0 && <span className="calendar-filter-count">{count}</span>}
                </label>
              );
            })}
          </div>
        </div>
      </aside>

      {/* Main Grid View */}
      <main className="calendar-main">
        {/* Navigation Toolbar */}
        <header className="calendar-toolbar">
          <div className="calendar-nav-group">
            <button 
              onClick={handleToday}
              className="btn" 
              style={{ padding: '6px 14px', fontSize: '0.82rem', fontWeight: '600' }}
            >
              Today
            </button>
            <div style={{ display: 'flex', gap: '4px' }}>
              <button onClick={handlePrev} className="btn" style={{ padding: '6px 10px', fontSize: '0.85rem' }}>&lt;</button>
              <button onClick={handleNext} className="btn" style={{ padding: '6px 10px', fontSize: '0.85rem' }}>&gt;</button>
            </div>
            <h2 className="calendar-toolbar-title">
              {viewMode === 'day' 
                ? currentDate.toLocaleDateString('default', { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' })
                : viewMode === 'week'
                  ? `Week of ${getWeekDays()[0].toLocaleDateString('default', { month: 'short', day: 'numeric' })} – ${getWeekDays()[6].toLocaleDateString('default', { month: 'short', day: 'numeric', year: 'numeric' })}`
                  : currentDate.toLocaleString('default', { month: 'long', year: 'numeric' })
              }
            </h2>
          </div>

          <div className="calendar-view-toggle">
            {['day', 'week', 'month', 'agenda'].map(mode => (
              <button
                key={mode}
                onClick={() => setViewMode(mode)}
                className={`calendar-view-toggle-btn ${viewMode === mode ? 'active' : ''}`}
                style={{ textTransform: 'capitalize' }}
              >
                {mode}
              </button>
            ))}
          </div>
        </header>

        {/* View Grid Body */}
        <div className="calendar-view-body">
          {/* MONTH VIEW */}
          {viewMode === 'month' && (
            <div className="calendar-month-grid" style={{ height: '100%', gridTemplateRows: 'auto repeat(6, 1fr)' }}>
              {['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map(d => (
                <div className="calendar-day-header" key={d}>{d}</div>
              ))}
              {getMonthCells().map((cell, idx) => {
                const events = getEventsForDay(cell.date);
                const isCellToday = isSameDay(cell.date, new Date());
                return (
                  <div 
                    key={idx} 
                    className={`calendar-day-cell ${!cell.isCurrentMonth ? 'other-month' : ''} ${isCellToday ? 'today' : ''}`}
                    onDoubleClick={() => openAddModalWithDate(cell.date)}
                    style={{ minHeight: 'auto', borderRight: '1px solid rgba(255, 255, 255, 0.02)', borderBottom: '1px solid rgba(255, 255, 255, 0.02)' }}
                  >
                    <div className="calendar-day-number">{cell.day}</div>
                    <div style={{ overflowY: 'auto', flex: 1, display: 'flex', flexDirection: 'column', gap: '3px', paddingRight: '2px' }}>
                      {events.map((ev) => (
                        <div 
                          key={ev.id} 
                          onClick={(e) => {
                            e.stopPropagation();
                            setSelectedEventId(ev.id);
                          }}
                          className={`calendar-mini-event ${getCategoryTheme(ev.category)}`}
                          title={`${ev.title} ${ev.location ? `@ ${ev.location}` : ''}`}
                        >
                          {!ev.is_all_day && (
                            <strong style={{ marginRight: '4px', opacity: 0.85 }}>
                              {formatTimeFriendly(ev.start)}
                            </strong>
                          )}
                          {ev.title}
                        </div>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* WEEK VIEW */}
          {viewMode === 'week' && (
            <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
              {/* Week columns header */}
              <div className="calendar-week-header-row">
                <div className="calendar-week-header-label-spacer"></div>
                {getWeekDays().map((day, i) => {
                  const isDayToday = isSameDay(day, new Date());
                  return (
                    <div key={i} className={`calendar-week-header-day ${isDayToday ? 'today' : ''}`}>
                      <span style={{ fontWeight: 500 }}>{day.toLocaleDateString('default', { weekday: 'short' })}</span>
                      <span className="calendar-week-header-day-num">{day.getDate()}</span>
                    </div>
                  );
                })}
              </div>

              {/* All-day events row */}
              <div className="calendar-all-day-row">
                <div className="calendar-week-header-label-spacer">All-day</div>
                {getWeekDays().map((day, idx) => {
                  const dayAllDay = getEventsForDay(day).filter(e => isMultiDayOrAllDay(e));
                  return (
                    <div key={idx} className="calendar-all-day-column">
                      {dayAllDay.map(ev => (
                        <div 
                          key={ev.id}
                          onClick={() => setSelectedEventId(ev.id)}
                          className={`calendar-mini-event ${getCategoryTheme(ev.category)}`}
                          style={{ margin: '2px 4px', cursor: 'pointer' }}
                          title={ev.title}
                        >
                          {ev.title}
                        </div>
                      ))}
                    </div>
                  );
                })}
              </div>

              {/* Day/Hour scrollable slots container */}
              <div className="calendar-hourly-container">
                {/* Hours labels column */}
                <div className="calendar-hour-labels">
                  {hourLabels.map((lbl, idx) => (
                    <div key={idx} className="calendar-hour-label-cell">
                      {lbl}
                    </div>
                  ))}
                </div>

                {/* Columns representing days */}
                <div className="calendar-hourly-grid">
                  <div className="calendar-hourly-bg-lines">
                    {hourLabels.map((_, idx) => (
                      <div key={idx} className="calendar-hourly-bg-line"></div>
                    ))}
                  </div>

                  {getWeekDays().map((day, colIdx) => {
                    const dayEvents = getEventsForDay(day);
                    const timedEvents = dayEvents.filter(e => !isMultiDayOrAllDay(e));
                    const timedEventsWithLayout = getTimedEventsWithLayout(timedEvents);
                    return (
                      <div 
                        key={colIdx} 
                        className="calendar-hourly-column"
                        onDoubleClick={(e) => handleHourlyColumnDoubleClick(day, e)}
                      >
                        {timedEventsWithLayout.map(ev => {
                          const themeClass = getCategoryTheme(ev.category);
                          return (
                            <div
                              key={ev.id}
                              onClick={() => setSelectedEventId(ev.id)}
                              className={`calendar-hourly-event ${themeClass}`}
                              style={getHourlyEventStyle(ev)}
                            >
                              <div className="calendar-hourly-event-title">{ev.title}</div>
                              <div className="calendar-hourly-event-time">
                                {formatTimeFriendly(ev.start)} – {formatTimeFriendly(ev.end)}
                              </div>
                              {ev.location && (
                                <div className="calendar-hourly-event-location">
                                  📍 {ev.location}
                                </div>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          )}

          {/* DAY VIEW */}
          {viewMode === 'day' && (
            <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
              {/* Day header */}
              <div className="calendar-week-header-row">
                <div className="calendar-week-header-label-spacer"></div>
                <div className="calendar-week-header-day today" style={{ padding: '8px 0', borderRight: 'none' }}>
                  <span style={{ fontWeight: 500, fontSize: '0.85em' }}>{currentDate.toLocaleDateString('default', { weekday: 'long' })}</span>
                  <span className="calendar-week-header-day-num">{currentDate.getDate()}</span>
                </div>
              </div>

              {/* All-day events row */}
              <div className="calendar-all-day-row">
                <div className="calendar-week-header-label-spacer">All-day</div>
                <div className="calendar-all-day-column" style={{ borderRight: 'none' }}>
                  {getEventsForDay(currentDate).filter(e => isMultiDayOrAllDay(e)).map(ev => (
                    <div 
                      key={ev.id}
                      onClick={() => setSelectedEventId(ev.id)}
                      className={`calendar-mini-event ${getCategoryTheme(ev.category)}`}
                      style={{ margin: '2px 4px', cursor: 'pointer' }}
                      title={ev.title}
                    >
                      {ev.title}
                    </div>
                  ))}
                </div>
              </div>

              {/* Hours grid */}
              <div className="calendar-hourly-container">
                <div className="calendar-hour-labels">
                  {hourLabels.map((lbl, idx) => (
                    <div key={idx} className="calendar-hour-label-cell">{lbl}</div>
                  ))}
                </div>

                <div className="calendar-hourly-grid">
                  <div className="calendar-hourly-bg-lines">
                    {hourLabels.map((_, idx) => (
                      <div key={idx} className="calendar-hourly-bg-line"></div>
                    ))}
                  </div>

                  <div 
                    className="calendar-hourly-column" 
                    style={{ borderRight: 'none' }}
                    onDoubleClick={(e) => handleHourlyColumnDoubleClick(currentDate, e)}
                  >
                    {getTimedEventsWithLayout(getEventsForDay(currentDate).filter(e => !isMultiDayOrAllDay(e))).map(ev => {
                      const themeClass = getCategoryTheme(ev.category);
                      return (
                        <div
                          key={ev.id}
                          onClick={() => setSelectedEventId(ev.id)}
                          className={`calendar-hourly-event ${themeClass}`}
                          style={getHourlyEventStyle(ev)}
                        >
                          <div className="calendar-hourly-event-title">{ev.title}</div>
                          <div className="calendar-hourly-event-time">
                            {formatTimeFriendly(ev.start)} – {formatTimeFriendly(ev.end)}
                          </div>
                          {ev.location && (
                            <div className="calendar-hourly-event-location">
                              📍 {ev.location}
                            </div>
                          )}
                          {ev.description && (
                            <div style={{ fontSize: '0.65rem', opacity: 0.75, marginTop: '2px', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                              {ev.description}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* AGENDA VIEW */}
          {viewMode === 'agenda' && (
            <div className="calendar-agenda-container">
              {filteredEvents.length === 0 ? (
                <div style={{ color: 'var(--text-muted)', textAlign: 'center', padding: 'var(--space-xl)', fontStyle: 'italic' }}>
                  No upcoming events match filters.
                </div>
              ) : (
                // Group by date
                Object.entries(
                  filteredEvents.reduce((acc, ev) => {
                    const dateStr = getLocalDateString(ev.start);
                    acc[dateStr] = acc[dateStr] || [];
                    acc[dateStr].push(ev);
                    return acc;
                  }, {})
                )
                  .sort(([d1], [d2]) => d1.localeCompare(d2))
                  .map(([dateKey, events]) => {
                    const dayDate = parseLocalISOString(dateKey + 'T00:00:00');
                    return (
                      <div key={dateKey} className="calendar-agenda-group">
                        <div className="calendar-agenda-date">
                          <span className="calendar-agenda-date-day">{dayDate.getDate()}</span>
                          <span className="calendar-agenda-date-sub">
                            {dayDate.toLocaleDateString('default', { weekday: 'short', month: 'short' })}
                          </span>
                        </div>
                        <div className="calendar-agenda-events">
                          {events.map(ev => {
                            const isAllDay = ev.is_all_day;
                            return (
                              <div 
                                key={ev.id} 
                                onClick={() => setSelectedEventId(ev.id)}
                                className="calendar-agenda-event-row"
                              >
                                <div className="calendar-agenda-event-time">
                                  {isAllDay ? 'All Day' : `${formatTimeFriendly(ev.start)} – ${formatTimeFriendly(ev.end)}`}
                                </div>
                                <div className="calendar-agenda-event-title-block">
                                  <span className={`calendar-agenda-event-dot ${getCategoryDotTheme(ev.category)}`}></span>
                                  <span className="calendar-agenda-event-title">{ev.title}</span>
                                </div>
                                <div className="calendar-agenda-event-meta">
                                  {ev.location && <span>📍 {ev.location}</span>}
                                  {ev.people && ev.people.length > 0 && (
                                    <span>👥 {ev.people.join(', ')}</span>
                                  )}
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    );
                  })
              )}
            </div>
          )}
        </div>
      </main>

      {/* EVENT DETAILS POPUP MODAL */}
      {selectedEventId && detailedEvent && (
        <div style={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.5)', backdropFilter: 'blur(4px)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 40 }}>
          <div className="glass-panel animate-slide-in" style={{ padding: 'var(--space-lg)', maxWidth: '460px', width: '90%', display: 'flex', flexDirection: 'column', gap: 'var(--space-md)' }}>
            
            {/* Header / Title */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', borderBottom: '1px solid rgba(255, 255, 255, 0.05)', paddingBottom: '8px' }}>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                <span 
                  className={`btn`} 
                  style={{ 
                    padding: '2px 8px', 
                    fontSize: '0.68em', 
                    borderRadius: '10px', 
                    width: 'max-content',
                    backgroundColor: getCategoryColor(detailedEvent.category) + '30',
                    color: getCategoryColor(detailedEvent.category),
                    fontWeight: 700,
                    textTransform: 'uppercase'
                  }}
                >
                  {detailedEvent.category}
                </span>
                <h3 style={{ fontSize: '1.25em', fontWeight: '700', color: '#fff', marginTop: '4px' }}>
                  {detailedEvent.title}
                </h3>
              </div>
              <button 
                onClick={() => setSelectedEventId(null)}
                style={{ background: 'transparent', border: 'none', color: 'var(--text-muted)', cursor: 'pointer', fontSize: '1.1em' }}
              >
                ✕
              </button>
            </div>

            {/* Time / Location / Details */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', fontSize: '0.85em', color: 'var(--text-secondary)' }}>
              
              {/* Importance badge */}
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <strong>Importance:</strong>
                <span style={{ 
                  color: detailedEvent.importance === 'critical' ? '#ef4444' : detailedEvent.importance === 'high' ? '#f59e0b' : '#34d399',
                  fontWeight: '700',
                  textTransform: 'uppercase',
                  fontSize: '0.8em',
                  background: 'rgba(255,255,255,0.03)',
                  padding: '2px 8px',
                  borderRadius: '4px'
                }}>
                  {detailedEvent.importance || 'normal'}
                </span>
              </div>

              {/* Time */}
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <span style={{ color: 'var(--accent-color)' }}>📅</span>
                <div>
                  <strong>{formatDateFriendly(detailedEvent.start)}</strong>
                  {!detailedEvent.is_all_day && (
                    <span style={{ marginLeft: '6px', opacity: 0.9 }}>
                      ({formatTimeFriendly(detailedEvent.start)} – {formatTimeFriendly(detailedEvent.end)})
                    </span>
                  )}
                  {detailedEvent.is_all_day && <span style={{ marginLeft: '6px', opacity: 0.9 }}>(All Day)</span>}
                </div>
              </div>

              {/* Recurrence description */}
              {detailedEvent.recurrence && (
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', opacity: 0.8 }}>
                  <span>🔁</span>
                  <span>
                    Repeats <strong>{detailedEvent.recurrence.freq}</strong> 
                    {detailedEvent.recurrence.interval > 1 ? ` every ${detailedEvent.recurrence.interval} intervals` : ''}
                    {detailedEvent.recurrence.end_type === 'until_date' ? ` until ${detailedEvent.recurrence.until_date}` : ''}
                    {detailedEvent.recurrence.end_type === 'after_count' ? ` for ${detailedEvent.recurrence.max_occurrences} times` : ''}
                  </span>
                </div>
              )}

              {/* Location */}
              {detailedEvent.location && (
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <span style={{ color: 'var(--accent-color)' }}>📍</span>
                  <span>{detailedEvent.location}</span>
                </div>
              )}

              {/* Guests */}
              {detailedEvent.people && detailedEvent.people.length > 0 && (
                <div style={{ display: 'flex', alignItems: 'flex-start', gap: '8px' }}>
                  <span style={{ color: 'var(--accent-color)' }}>👥</span>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px' }}>
                    {detailedEvent.people.map((p, idx) => (
                      <span key={idx} style={{ background: 'rgba(255,255,255,0.05)', padding: '2px 8px', borderRadius: '12px', fontSize: '0.85em' }}>
                        {p}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {/* Description */}
              {detailedEvent.description && (
                <div style={{ background: 'rgba(0,0,0,0.15)', padding: '10px', border: '1px solid rgba(255,255,255,0.03)', borderRadius: '6px', marginTop: '6px' }}>
                  <div style={{ fontWeight: 600, fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '4px' }}>Description:</div>
                  <div style={{ whiteSpace: 'pre-wrap', color: 'var(--text-primary)' }}>{detailedEvent.description}</div>
                </div>
              )}

              {/* Conflict alerts in details */}
              {(() => {
                const conflicts = calendarEvents.filter(e => {
                  if (e.id === detailedEvent.id || e.is_all_day) return false;
                  const dStart = parseLocalISOString(detailedEvent.start);
                  const dEnd = parseLocalISOString(detailedEvent.end);
                  const eStart = parseLocalISOString(e.start);
                  const eEnd = parseLocalISOString(e.end);
                  return eStart < dEnd && eEnd > dStart;
                });
                if (conflicts.length > 0) {
                  return (
                    <div className="calendar-conflict-alert" style={{ marginTop: '6px' }}>
                      <ABIcon name="warning" size={14} style={{ color: '#ef4444' }} />
                      <span>
                        Conflict Warning: Overlaps with <strong>"{conflicts.map(c => c.title).join(', ')}"</strong>
                      </span>
                    </div>
                  );
                }
                return null;
              })()}

              {/* Alert Chains Generated by AIE */}
              {detailedEvent.alerts && detailedEvent.alerts.length > 0 && (
                <div style={{ marginTop: '10px' }}>
                  <div style={{ fontWeight: 600, fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '6px', display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <ABIcon name="bell" size={12} /> Smart Alert Chain (AIE Rules):
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', fontSize: '0.9em' }}>
                    {detailedEvent.alerts.map((al) => {
                      const isFired = al.status === 'fired';
                      const isDismissed = al.status === 'dismissed';
                      const isSnoozed = al.status === 'snoozed';
                      return (
                        <div 
                          key={al.id} 
                          style={{ 
                            display: 'flex', 
                            justifyContent: 'space-between', 
                            alignItems: 'center', 
                            background: isFired ? 'rgba(255,255,255,0.01)' : 'rgba(255,255,255,0.03)',
                            borderLeft: `2.5px solid ${isFired ? 'var(--text-muted)' : isSnoozed ? 'var(--status-approval)' : 'var(--accent-color)'}`,
                            padding: '4px 8px', 
                            borderRadius: '4px',
                            opacity: (isFired || isDismissed) ? 0.5 : 1
                          }}
                        >
                          <div style={{ display: 'flex', flexDirection: 'column' }}>
                            <span style={{ fontSize: '0.92em', color: 'var(--text-primary)' }}>{al.message}</span>
                            <span style={{ fontSize: '0.75em', color: 'var(--text-muted)' }}>
                              Fire at: {formatDateFriendly(al.fire_at)} {formatTimeFriendly(al.fire_at)}
                            </span>
                          </div>
                          <span style={{ 
                            fontSize: '0.78em', 
                            fontWeight: '600', 
                            textTransform: 'uppercase',
                            color: isFired ? 'var(--text-muted)' : isSnoozed ? 'var(--status-approval)' : 'var(--status-running)'
                          }}>
                            {al.status}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>

            {/* Action buttons */}
            <div style={{ display: 'flex', gap: '8px', justifyContent: 'space-between', borderTop: '1px solid rgba(255,255,255,0.05)', paddingTop: '12px', marginTop: '6px' }}>
              <button 
                onClick={() => handleDeleteEvent(detailedEvent.id)}
                className="btn btn-danger" 
                style={{ padding: '6px 14px', fontSize: '0.82rem' }}
              >
                Delete Event
              </button>
              <div style={{ display: 'flex', gap: '8px' }}>
                <button 
                  onClick={() => setSelectedEventId(null)}
                  className="btn" 
                  style={{ padding: '6px 14px', fontSize: '0.82rem' }}
                >
                  Cancel
                </button>
                <button 
                  onClick={openEditModal}
                  className="btn btn-primary" 
                  style={{ padding: '6px 14px', fontSize: '0.82rem' }}
                >
                  Edit Event
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ADD EVENT DIALOG MODAL */}
      {showAddModal && (
        <div style={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.7)', backdropFilter: 'blur(5px)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 50 }}>
          <form 
            onSubmit={handleAddEventSubmit}
            className="glass-panel" 
            style={{ padding: 'var(--space-lg)', maxWidth: '450px', width: '90%', display: 'flex', flexDirection: 'column', gap: 'var(--space-sm)' }}
          >
            <h3 style={{ fontSize: '1em', fontWeight: '600', borderBottom: '1px solid var(--border-color)', paddingBottom: '4px', display: 'flex', alignItems: 'center', gap: '6px', color: '#fff' }}>
              <ABIcon name="calendar" size={14} /> Add Event Details
            </h3>

            {/* Title */}
            <input 
              type="text" 
              placeholder="Title" 
              required
              value={formState.title} 
              onChange={e => setFormState({...formState, title: e.target.value})} 
              className="input-box" 
            />

            {/* Category / Importance */}
            <div style={{ display: 'flex', gap: '8px' }}>
              <select 
                value={formState.category} 
                onChange={e => setFormState({...formState, category: e.target.value})} 
                className="input-box" 
                style={{ flex: 1 }}
              >
                {CATEGORIES.map(c => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select>
              <select 
                value={formState.importance} 
                onChange={e => setFormState({...formState, importance: e.target.value})} 
                className="input-box" 
                style={{ flex: 1 }}
              >
                <option value="low">Low Importance</option>
                <option value="normal">Normal Importance</option>
                <option value="high">High Importance</option>
                <option value="critical">Critical Importance</option>
              </select>
            </div>

            {/* Date/Time pickers */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
              <label style={{ fontSize: '0.8em', color: 'var(--text-muted)' }}>Start Date & Time</label>
              <div style={{ display: 'flex', gap: '6px' }}>
                <input 
                  type="date" 
                  required
                  value={formState.startDate} 
                  onChange={e => setFormState({...formState, startDate: e.target.value})} 
                  className="input-box" 
                  style={{ flex: 2 }} 
                />
                {!formState.isAllDay && (
                  <input 
                    type="time" 
                    required
                    value={formState.startTime} 
                    onChange={e => setFormState({...formState, startTime: e.target.value})} 
                    className="input-box" 
                    style={{ flex: 1 }} 
                  />
                )}
              </div>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
              <label style={{ fontSize: '0.8em', color: 'var(--text-muted)' }}>End Date & Time</label>
              <div style={{ display: 'flex', gap: '6px' }}>
                <input 
                  type="date" 
                  required
                  value={formState.endDate} 
                  onChange={e => setFormState({...formState, endDate: e.target.value})} 
                  className="input-box" 
                  style={{ flex: 2 }} 
                />
                {!formState.isAllDay && (
                  <input 
                    type="time" 
                    required
                    value={formState.endTime} 
                    onChange={e => setFormState({...formState, endTime: e.target.value})} 
                    className="input-box" 
                    style={{ flex: 1 }} 
                  />
                )}
              </div>
            </div>

            {/* All Day */}
            <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '0.85em', cursor: 'pointer', userSelect: 'none' }}>
              <input 
                type="checkbox" 
                checked={formState.isAllDay} 
                onChange={e => setFormState({...formState, isAllDay: e.target.checked})} 
              />
              All-Day Event
            </label>

            {/* Recurrence Sub-Form */}
            <div className="calendar-recurrence-panel">
              <label style={{ fontSize: '0.8rem', fontWeight: '700', color: 'var(--text-secondary)', display: 'flex', alignItems: 'center', gap: '4px' }}>
                🔁 Recurrence Rules
              </label>
              <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                <select 
                  value={formState.recurrence.freq} 
                  onChange={e => setFormState({
                    ...formState, 
                    recurrence: { ...formState.recurrence, freq: e.target.value }
                  })}
                  className="input-box"
                  style={{ flex: 1, fontSize: '0.8rem' }}
                >
                  <option value="none">Does not repeat</option>
                  <option value="daily">Daily</option>
                  <option value="weekly">Weekly</option>
                  <option value="monthly">Monthly</option>
                  <option value="yearly">Yearly</option>
                </select>
                
                {formState.recurrence.freq !== 'none' && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <span style={{ fontSize: '0.8rem' }}>Every</span>
                    <input 
                      type="number" 
                      min="1" 
                      value={formState.recurrence.interval} 
                      onChange={e => setFormState({
                        ...formState,
                        recurrence: { ...formState.recurrence, interval: parseInt(e.target.value) || 1 }
                      })} 
                      className="input-box" 
                      style={{ width: '50px', padding: '4px', fontSize: '0.8rem', textAlign: 'center' }} 
                    />
                    <span style={{ fontSize: '0.8rem' }}>interval(s)</span>
                  </div>
                )}
              </div>

              {formState.recurrence.freq !== 'none' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', marginTop: '4px' }}>
                  <label style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Ends</label>
                  <select 
                    value={formState.recurrence.endType} 
                    onChange={e => setFormState({
                      ...formState,
                      recurrence: { ...formState.recurrence, endType: e.target.value }
                    })}
                    className="input-box"
                    style={{ fontSize: '0.8rem' }}
                  >
                    <option value="never">Never ends</option>
                    <option value="until_date">On specific date</option>
                    <option value="after_count">After occurrences count</option>
                  </select>

                  {formState.recurrence.endType === 'until_date' && (
                    <input 
                      type="date" 
                      required
                      value={formState.recurrence.untilDate} 
                      onChange={e => setFormState({
                        ...formState,
                        recurrence: { ...formState.recurrence, untilDate: e.target.value }
                      })} 
                      className="input-box" 
                      style={{ fontSize: '0.8rem', marginTop: '2px' }} 
                    />
                  )}

                  {formState.recurrence.endType === 'after_count' && (
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginTop: '2px' }}>
                      <span style={{ fontSize: '0.8rem' }}>Limit:</span>
                      <input 
                        type="number" 
                        min="1" 
                        required
                        value={formState.recurrence.maxOccurrences} 
                        onChange={e => setFormState({
                          ...formState,
                          recurrence: { ...formState.recurrence, maxOccurrences: parseInt(e.target.value) || 10 }
                        })} 
                        className="input-box" 
                        style={{ width: '60px', fontSize: '0.8rem' }} 
                      />
                      <span style={{ fontSize: '0.8rem' }}>occurrences</span>
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Location */}
            <input 
              type="text" 
              placeholder="Location (e.g. Google Meet, Room 4)" 
              value={formState.location} 
              onChange={e => setFormState({...formState, location: e.target.value})} 
              className="input-box" 
            />

            {/* Description */}
            <textarea 
              placeholder="Description details" 
              value={formState.description} 
              onChange={e => setFormState({...formState, description: e.target.value})} 
              className="input-box" 
              style={{ height: '50px', resize: 'none' }} 
            />

            {/* People */}
            <input 
              type="text" 
              placeholder="Guests (comma-separated emails/names)" 
              value={formState.people} 
              onChange={e => setFormState({...formState, people: e.target.value})} 
              className="input-box" 
            />

            {/* Conflict Warnings display */}
            {formConflicts.length > 0 && (
              <div className="calendar-conflict-alert">
                <ABIcon name="warning" size={14} style={{ color: '#ef4444' }} />
                <span>
                  Conflict: Overlaps with <strong>"{formConflicts.map(c => c.title).join(', ')}"</strong>
                </span>
              </div>
            )}

            {/* Actions */}
            <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end', marginTop: 'var(--space-sm)' }}>
              <button 
                type="button" 
                onClick={() => setShowAddModal(false)} 
                className="btn"
              >
                Cancel
              </button>
              <button 
                type="submit" 
                className="btn btn-primary"
              >
                Save Event
              </button>
            </div>
          </form>
        </div>
      )}

      {/* EDIT EVENT DIALOG MODAL */}
      {showEditModal && (
        <div style={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.7)', backdropFilter: 'blur(5px)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 50 }}>
          <form 
            onSubmit={handleEditEventSubmit}
            className="glass-panel" 
            style={{ padding: 'var(--space-lg)', maxWidth: '450px', width: '90%', display: 'flex', flexDirection: 'column', gap: 'var(--space-sm)' }}
          >
            <h3 style={{ fontSize: '1em', fontWeight: '600', borderBottom: '1px solid var(--border-color)', paddingBottom: '4px', display: 'flex', alignItems: 'center', gap: '6px', color: '#fff' }}>
              <ABIcon name="calendar" size={14} /> Edit Event Details
            </h3>

            {/* Title */}
            <input 
              type="text" 
              placeholder="Title" 
              required
              value={formState.title} 
              onChange={e => setFormState({...formState, title: e.target.value})} 
              className="input-box" 
            />

            {/* Category / Importance */}
            <div style={{ display: 'flex', gap: '8px' }}>
              <select 
                value={formState.category} 
                onChange={e => setFormState({...formState, category: e.target.value})} 
                className="input-box" 
                style={{ flex: 1 }}
              >
                {CATEGORIES.map(c => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select>
              <select 
                value={formState.importance} 
                onChange={e => setFormState({...formState, importance: e.target.value})} 
                className="input-box" 
                style={{ flex: 1 }}
              >
                <option value="low">Low Importance</option>
                <option value="normal">Normal Importance</option>
                <option value="high">High Importance</option>
                <option value="critical">Critical Importance</option>
              </select>
            </div>

            {/* Date/Time pickers */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
              <label style={{ fontSize: '0.8em', color: 'var(--text-muted)' }}>Start Date & Time</label>
              <div style={{ display: 'flex', gap: '6px' }}>
                <input 
                  type="date" 
                  required
                  value={formState.startDate} 
                  onChange={e => setFormState({...formState, startDate: e.target.value})} 
                  className="input-box" 
                  style={{ flex: 2 }} 
                />
                {!formState.isAllDay && (
                  <input 
                    type="time" 
                    required
                    value={formState.startTime} 
                    onChange={e => setFormState({...formState, startTime: e.target.value})} 
                    className="input-box" 
                    style={{ flex: 1 }} 
                  />
                )}
              </div>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
              <label style={{ fontSize: '0.8em', color: 'var(--text-muted)' }}>End Date & Time</label>
              <div style={{ display: 'flex', gap: '6px' }}>
                <input 
                  type="date" 
                  required
                  value={formState.endDate} 
                  onChange={e => setFormState({...formState, endDate: e.target.value})} 
                  className="input-box" 
                  style={{ flex: 2 }} 
                />
                {!formState.isAllDay && (
                  <input 
                    type="time" 
                    required
                    value={formState.endTime} 
                    onChange={e => setFormState({...formState, endTime: e.target.value})} 
                    className="input-box" 
                    style={{ flex: 1 }} 
                  />
                )}
              </div>
            </div>

            {/* All Day */}
            <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '0.85em', cursor: 'pointer', userSelect: 'none' }}>
              <input 
                type="checkbox" 
                checked={formState.isAllDay} 
                onChange={e => setFormState({...formState, isAllDay: e.target.checked})} 
              />
              All-Day Event
            </label>

            {/* Recurrence Sub-Form */}
            <div className="calendar-recurrence-panel">
              <label style={{ fontSize: '0.8rem', fontWeight: '700', color: 'var(--text-secondary)', display: 'flex', alignItems: 'center', gap: '4px' }}>
                🔁 Recurrence Rules
              </label>
              <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                <select 
                  value={formState.recurrence.freq} 
                  onChange={e => setFormState({
                    ...formState, 
                    recurrence: { ...formState.recurrence, freq: e.target.value }
                  })}
                  className="input-box"
                  style={{ flex: 1, fontSize: '0.8rem' }}
                >
                  <option value="none">Does not repeat</option>
                  <option value="daily">Daily</option>
                  <option value="weekly">Weekly</option>
                  <option value="monthly">Monthly</option>
                  <option value="yearly">Yearly</option>
                </select>
                
                {formState.recurrence.freq !== 'none' && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <span style={{ fontSize: '0.8rem' }}>Every</span>
                    <input 
                      type="number" 
                      min="1" 
                      value={formState.recurrence.interval} 
                      onChange={e => setFormState({
                        ...formState,
                        recurrence: { ...formState.recurrence, interval: parseInt(e.target.value) || 1 }
                      })} 
                      className="input-box" 
                      style={{ width: '50px', padding: '4px', fontSize: '0.8rem', textAlign: 'center' }} 
                    />
                    <span style={{ fontSize: '0.8rem' }}>interval(s)</span>
                  </div>
                )}
              </div>

              {formState.recurrence.freq !== 'none' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', marginTop: '4px' }}>
                  <label style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Ends</label>
                  <select 
                    value={formState.recurrence.endType} 
                    onChange={e => setFormState({
                      ...formState,
                      recurrence: { ...formState.recurrence, endType: e.target.value }
                    })}
                    className="input-box"
                    style={{ fontSize: '0.8rem' }}
                  >
                    <option value="never">Never ends</option>
                    <option value="until_date">On specific date</option>
                    <option value="after_count">After occurrences count</option>
                  </select>

                  {formState.recurrence.endType === 'until_date' && (
                    <input 
                      type="date" 
                      required
                      value={formState.recurrence.untilDate} 
                      onChange={e => setFormState({
                        ...formState,
                        recurrence: { ...formState.recurrence, untilDate: e.target.value }
                      })} 
                      className="input-box" 
                      style={{ fontSize: '0.8rem', marginTop: '2px' }} 
                    />
                  )}

                  {formState.recurrence.endType === 'after_count' && (
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginTop: '2px' }}>
                      <span style={{ fontSize: '0.8rem' }}>Limit:</span>
                      <input 
                        type="number" 
                        min="1" 
                        required
                        value={formState.recurrence.maxOccurrences} 
                        onChange={e => setFormState({
                          ...formState,
                          recurrence: { ...formState.recurrence, maxOccurrences: parseInt(e.target.value) || 10 }
                        })} 
                        className="input-box" 
                        style={{ width: '60px', fontSize: '0.8rem' }} 
                      />
                      <span style={{ fontSize: '0.8rem' }}>occurrences</span>
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Location */}
            <input 
              type="text" 
              placeholder="Location (e.g. Google Meet, Room 4)" 
              value={formState.location} 
              onChange={e => setFormState({...formState, location: e.target.value})} 
              className="input-box" 
            />

            {/* Description */}
            <textarea 
              placeholder="Description details" 
              value={formState.description} 
              onChange={e => setFormState({...formState, description: e.target.value})} 
              className="input-box" 
              style={{ height: '50px', resize: 'none' }} 
            />

            {/* People */}
            <input 
              type="text" 
              placeholder="Guests (comma-separated emails/names)" 
              value={formState.people} 
              onChange={e => setFormState({...formState, people: e.target.value})} 
              className="input-box" 
            />

            {/* Conflict Warnings display */}
            {formConflicts.length > 0 && (
              <div className="calendar-conflict-alert">
                <ABIcon name="warning" size={14} style={{ color: '#ef4444' }} />
                <span>
                  Conflict: Overlaps with <strong>"{formConflicts.map(c => c.title).join(', ')}"</strong>
                </span>
              </div>
            )}

            {/* Actions */}
            <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end', marginTop: 'var(--space-sm)' }}>
              <button 
                type="button" 
                onClick={() => setShowEditModal(false)} 
                className="btn"
              >
                Cancel
              </button>
              <button 
                type="submit" 
                className="btn btn-primary"
              >
                Update Event
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
