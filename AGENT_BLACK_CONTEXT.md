# AgentBlack (vNext) — System Context & Reference Specification

This document provides a complete context, architectural blueprint, capabilities list, and tool reference specification for **AgentBlack (vNext)**. It is structured to serve as context for an AI system interacting with or managing the AgentBlack codebase.

---

## 1. Executive Summary & Core Philosophy

AgentBlack is an autonomous, model-native personal assistant designed to operate continuously, handle complex multi-step goals, and manage its own long-term state. 

### Core Design Principles
*   **Model-Native Reasoning:** Eliminates pre-detectors, query analyzers, and post-execution summarization layers ("middleware bloat"). It relies on the LLM's native capabilities to plan, execute, and verify tasks.
*   **Single-Agent Orchestration Loop:** Runs a deterministic state machine: `Plan → Act → Verify → Complete`.
*   **Active Context Paging:** Employs a multi-tiered memory system (Ultimate Context Manager) that pages relevant information in and out of the active context window, preventing context window saturation and the "lost-in-the-middle" effect.
*   **Durable Autonomy:** Maintains session state persistently in databases, allowing long-running tasks to be paused, resumed, and recovered after system crashes.
*   **Key Rotation Management:** Supports automatic key rotation across up to 10 Google Gemini API keys to circumvent API quota limits and ensure continuous execution.

---

## 2. System Architecture

The AgentBlack architecture consists of three core pillars: **The Core Orchestrator**, **The Ultimate Context Manager (UCM)**, and **The Tool Execution Bus**.

```mermaid
graph TD
    User([User CLI / Input]) --> Orchestrator[Core Orchestrator Loop]
    Orchestrator --> UCM[Ultimate Context Manager]
    Orchestrator --> ToolBus[Tool Execution Bus]
    
    subgraph UCM Memory Tiers
        Working[Working Memory: Native LLM Context]
        Scratchpad[Scratchpad: data/scratchpad.md]
        Episodic[Episodic Memory: SQLite Logs]
        Semantic[Semantic Memory: SQLite Vector DB]
        Procedural[Procedural Memory: Persona & SOUL.md]
    end
    
    UCM --> Working
    UCM --> Scratchpad
    UCM --> Episodic
    UCM --> Semantic
    UCM --> Procedural
    
    subgraph System Managers
        AlertIntel[Alert Intelligence Engine]
        CalManager[Calendar Manager]
        RemManager[Reminder Manager]
        SysNotifier[System Notifier Thread]
    end
    
    ToolBus --> SystemManagers[System Managers & Tools]
    SystemManagers --> AlertIntel
    SystemManagers --> CalManager
    SystemManagers --> RemManager
    SystemManagers --> SysNotifier
```

### 2.1 The Core Orchestrator (`runtime/orchestrator.py`)
Manages the loop:
1. Receives input (user prompt or system event).
2. Instructs UCM to load relevant semantic, episodic, and scratchpad context.
3. Packages the prompt payload and dispatches it to the LLM (e.g., `gemini-3.5-flash`).
4. Evaluates response:
    * If LLM emits **Tool Calls**, dispatches them to the Tool Bus, captures outputs, and loops back.
    * If LLM emits **JSON Response** with `{"done": true}`, completes the task.

### 2.2 The Ultimate Context Manager (UCM)
Implements five distinct tiers of memory:
1.  **Working Memory (LLM Context Window):** Ephemeral context window containing the immediate prompt history.
2.  **Scratchpad (`data/scratchpad.md`):** Persistence space for intermediate thoughts, checklists, plans, and task breakdowns. The agent writes to and reads from this tool natively to avoid losing track of long-running workflows.
3.  **Episodic Memory (SQLite):** Time-ordered log of all events, tool calls, and observations. Automatically compressed and pruned.
4.  **Semantic Memory (SQLite Vector + User Profile):** Distilled facts, user preferences, names, and general knowledge. Vector search provides similarity-based context lookup.
5.  **Procedural Memory:** Curated files/prompts containing identity constraints, behavioral contracts, and capabilities.

### 2.3 Notification & Alert Loop
*   **System Notifier (`managers/system_notifier.py`):** Runs a background loop displaying notifications on the terminal console and processing user responses (`Accept`, `Dismiss`, `Snooze`, `Reschedule`).
*   **Snooze Routing:** When the user snoozes a notification, the event is routed directly to the LLM. The LLM prompts the user for the snooze duration and invokes the calendar snooze API.
*   **Reschedule Routing:** When the user reschedules, the LLM asks the user for the new time, checks for conflicts, and updates the event.

---

## 3. Tool Reference Specification

AgentBlack features 6 modules containing a total of **42 LLM-callable tools**.

### 3.1 File Operations (`tools/file_tools.py`)
*   `list_files(directory: str = None, pattern: str = "*")`: List files, subdirectory structures, sizes, and extensions.
*   `read_file(file_path: str)`: Reads text-based contents of a file.
*   `write_file(file_path: str, content: str, append: bool = False)`: Writes or appends content to a file, creating directories automatically.
*   `copy_file(source: str, destination: str)`: Copies files.
*   `delete_file(file_path: str)`: Deletes files (requires approval checks in safe mode).

### 3.2 Scratchpad Operations (`tools/scratchpad_tools.py`)
*   `write_scratchpad(key: str, content: str)`: Store/update a plan or checklist entry (e.g., `plan`, `milestones`, `results`).
*   `read_scratchpad(key: str = "")`: Retrieve a specific scratchpad entry, or all entries.
*   `clear_scratchpad(key: str = "")`: Clear a specific entry or clear the entire scratchpad.
*   `list_scratchpad()`: List all active keys in the scratchpad.

### 3.3 Memory Operations (`tools/memory_tools.py`)
*   `remember_fact(content: str, category: str = "general")`: Stores facts in long-term semantic memory.
*   `recall_facts(query: str, limit: int = 5)`: Semantic similarity search across long-term memories.
*   `forget_fact(fact_id: str)`: Delete a semantic memory by ID.
*   `update_user_profile(key: str, value: str)`: Updates profile parameters (e.g., name, location).
*   `get_user_profile()`: Returns the complete user profile key-value dictionary.

### 3.4 Todo Operations (`tools/todo_tools.py`)
*   `todo_view_todo_list()`: Show all items in the to-do list.
*   `todo_add_todo_item(item: str)`: Add an item.
*   `todo_remove_todo_item(item: str)`: Removes an item using keyword-matching logic.
*   `todo_clear_todo_list()`: Clears all items.

### 3.5 Time Utilities (`tools/time_tools.py`)
*   `time_get_current_time()`: Retrieves current system date, time, weekday, and year.
*   `time_get_time_in_timezone(timezone: str)`: Gets current time in any IANA timezone.
*   `time_calculate_time_difference(start_time: str, end_time: str, format: str = "%Y-%m-%d %H:%M:%S")`: Calculates interval duration between two times.

### 3.6 System & Code Operations (`tools/system_tools.py` & `tools/code_tools.py`)
*   `get_sys_info()`: Checks system CPU, OS, RAM, and disk utilization.
*   `run_terminal_command(command: str)`: Executes commands in the local shell.
*   `python(code: str)`: Executes Python code dynamically inside a tempfile sandbox.
*   `analyze(code: str)`: Performs static AST syntax parsing of Python code.

### 3.7 Hybrid Web Search (`tools/web_tools.py`)
*   `web_search(query: str, mode: str = "rapid")`: Search the web using Google Search API.
    *   `mode="rapid"`: Single grounded query for quick answers and lookup.
    *   `mode="detailed"`: Multi-step LangGraph Deep Research agent. Runs query generation (generating up to 5 sub-queries), parallel web scraping, reflection loops (up to 3 times to find and fill knowledge gaps), and final synthesis.

---

## 4. Calendar & Scheduling System

The Calendar System is built on an SQLite database (`data/calendar.db`) managed by the `CalendarManager` and analyzed by the `AlertIntelligenceEngine` (AIE).

### 4.1 Calendar Tools (`tools/calendar_tools.py`)
*   `calendar_add_event(title: str, start_time: str, end_time: str, category: str, importance: str, description: str = "", location: str = "", people: List[str] = None, custom_alerts: List[Dict] = None)`: Add an event and automatically generate its alert chain.
*   `calendar_add_birthday(name: str, date: str, importance: str = "normal")`: Convenience tool to add a birthday.
*   `calendar_update_event(...)`: Modify event properties and regenerate alert chains.
*   `calendar_delete_event(event_id: str)`: Remove event and its alert chains.
*   `calendar_get_event(event_id: str)`: Fetch detailed event metadata.
*   `calendar_list_events(start_date: str = None, end_date: str = None, category: str = None)`: List events.
*   `calendar_search_events(query: str)`: Search text in titles, descriptions, and locations.
*   `calendar_view_day(date: str)`, `calendar_view_week(date: str)`, `calendar_view_month(year: int, month: int)`: Grid view utilities.
*   `calendar_get_agenda(days_ahead: int = 7)`: Get chronological agenda list.
*   `calendar_get_upcoming(limit: int = 5)`: Get next scheduled events.
*   `calendar_check_conflicts(start_time: str, end_time: str, exclude_event_id: str = None)`: Checks overlap conflicts.
*   `calendar_snooze_alert(alert_id: str, snooze_minutes: int)`: Reschedule an alert to a later time.
*   `calendar_dismiss_alert(alert_id: str)`: Mark alert as dismissed/done.
*   `calendar_list_pending_alerts(hours_ahead: int = 24)`: Get active notifications scheduled to fire soon.

---

## 5. Alert Intelligence Engine (AIE) Rules

Instead of setting generic reminders, AgentBlack runs a rule-based generator (`managers/alert_intelligence.py`) that creates a contextual **alert chain** for each event upon creation or updates.

### 5.1 Birthday Alert Chains
*   **Important Birthday (High / Critical importance):** Creates a 3-alert chain:
    1.  **Day Before at 09:00 AM:** *"Tomorrow is {name}'s birthday! Plan ahead — get a gift, write a card..."*
    2.  **Day Of at 09:00 AM:** *"Today is {name}'s birthday! Don't forget to wish them!"*
    3.  **Day Of at 21:00 PM (9:00 PM):** *"Have you wished {name} a happy birthday yet? There's still time tonight!"*
*   **Normal Birthday (Normal / Low importance):** Creates a 1-alert chain:
    1.  **Day Before at 21:00 PM (9:00 PM):** *"Tomorrow is {name}'s birthday — send them a message!"*

### 5.2 Meeting / Work Alert Chains
*   **Critical:** Day before at start time, 2 hours before, and 15 minutes before.
*   **High:** 1 hour before and 15 minutes before.
*   **Normal:** 30 minutes before.
*   **Low:** 10 minutes before.

### 5.3 Travel / Flight Alert Chains
*   **All Travel events:**
    1.  **Day before at 08:00 PM:** *"Tomorrow: {title}. Bags packed? Check-in open? Docs ready?"*
    2.  **3 hours before departure:** *"In 3 hours: {title}. Time to head to airport."*
    3.  **2 hours before departure (Critical):** *"2 hours to departure. Leave now!"*

### 5.4 Deadline Alert Chains
*   **Critical:** 1 week before at 9:00 AM, 3 days before at 9:00 AM, 1 day before at 9:00 AM, and day of at 9:00 AM.
*   **High:** 3 days before, 1 day before, and day of at 9:00 AM.
*   **Normal:** 1 day before and day of at 9:00 AM.
*   **Low:** Day of at 9:00 AM.

### 5.5 Other Specialized Categories
*   **Health:** Night before at 6:00 PM, and 2 hours before the appointment.
*   **Workout:** 30 minutes before.
*   **Holiday / All-Day:** Day before at 8:00 AM.
*   **Personal / Social:** 
    *   *High/Critical:* Day before at 9:00 AM, and 1 hour before.
    *   *Normal/Low:* 1 hour before.
*   **Default Fallback:** 30 minutes before the event.

---

## 6. Smart Reminders & Recurrence Engine

*   **One-Time Reminders (`reminder_set_reminder`):** Specific date-time triggers.
*   **Recurring Reminders (`reminder_set_recurring_reminder`):** Evaluated via a recurrence calculator engine (`managers/recurrence_calculator.py`).
    *   **Types:** `daily`, `weekly`, `monthly`, `yearly`, `custom`.
    *   Supports weekday filters, interval configurations, start/end date constraints, occurrence limits, and skipping occurrences.
*   **Background Checker Daemon:** A background thread polls `data/reminders.json` every 30 seconds, evaluating occurrences and dispatching alerts.

---

## 7. Interactive Dialog Flow Examples

### 7.1 Snoozing a Smart Calendar Notification
```
[System Notifier] 🎂 Alert: Tomorrow is John's birthday! 
Actions: [A]ccept / [D]ismiss / [S]nooze / [R]eschedule
Input: snooze

You: snooze
AgentBlack: [Thought] The user wants to snooze the john-birthday-alert.
AgentBlack: How long would you like to snooze John's birthday alert for?
Input: snooze it for 2 hours

You: snooze it for 2 hours
AgentBlack: [Action] Calling calendar_snooze_alert(alert_id="...", snooze_minutes=120)
AgentBlack: John's birthday alert has been successfully snoozed for 2 hours.
```

### 7.2 Event Conflict Resolution
If an event overlap is detected, the agent queries conflicts and negotiates time slot options:
1.  **Conflict Check:** `calendar_check_conflicts("2026-06-06 14:00:00", "2026-06-06 15:30:00")`
2.  **State Synthesis:**
    *   If conflict severity is high, the agent halts the insertion, alerts the user, and presents open slots.
    *   Calls `calendar_list_events()` or views day schedule to suggest alternatives.

---

## 8. Card UI Skill — Syntax Reference & Spatial Awareness Rules

AgentBlack renders rich visual cards inline in chat. You have **full creative freedom** over card content — put anything inside a card. However, you **must obey the spatial layout rules below** to produce consistent, professional UI output.

---

### 8.1 Basic Card Syntax

A single standalone card (full-width):
```
::: card title="Card Title" icon="iconname"
Your content here — any markdown, badges, values, text.
**Bold values**, `Status: Active` badges, progress bars, lists.
:::
```

Optional attributes on a card:
- `title="..."` — Card header label (required)
- `icon="..."` — Icon name from the Named Icon Set below (optional)
- `featured` — Adds a purple accent highlight to this card (optional, use for "most important" card in a row)

---

### 8.2 Multi-Column Row Syntax

Wrap multiple cards in a `card-row` to place them side-by-side:
```
::: card-row cols=3
  ::: card title="CPU Usage" icon="cpu"
  **24.8%**
  `Status: Stable`
  :::
  ::: card title="RAM Usage" icon="ram"
  **4.2 GB**
  `Warning: 52% of 8 GB`
  :::
  ::: card title="Network Ping" icon="network"
  **12 ms**
  `Status: Excellent`
  :::
:::
```

**Supported `cols` values:**
| Value | Grid Layout | Best For |
|-------|-------------|----------|
| `cols=2` | 50% / 50% | Two equal cards |
| `cols=3` | 33% / 33% / 33% | Three equal cards |
| `cols=4` | 25% / 25% / 25% / 25% | Four compact metric cards |
| `cols=2-1` | 66% / 33% | Main content card + smaller sidebar card |
| `cols=1-2` | 33% / 66% | Smaller sidebar card + main content card |

You **must always specify `cols`** — there is no auto-detection fallback. Choosing the right `cols` value is part of your UI awareness responsibility.

---

### 8.3 Mandatory Spatial Awareness Rules

These rules are **non-negotiable**. Violating them produces broken, inconsistent UI.

**Rule 1 — Density Matching (CRITICAL)**
All cards in the same `card-row` must have approximately the same visual density (amount of content). If card 1 has a title + 1 value + 1 badge, all other cards in that row must also have roughly 1 value + 1 badge. Never put a 2-line card next to an 8-line card in the same row.

**Rule 2 — Column Count Content Limits**
Match card content density to the column count:
- `cols=2` → Cards can be richly detailed (up to 6–8 lines each)
- `cols=3` → Cards must be medium density (3–5 lines each)
- `cols=4` → Cards must be compact (1–3 lines: title + value + badge only)
- Never exceed 4 columns in a `card-row`

**Rule 3 — Content Type Homogeneity**
Cards in the same row must be the same content category:
- ✅ Row of metrics, row of tasks, row of events, row of people
- ❌ Never mix a metric card with a person card in the same row
- Exception: `cols=2-1` or `cols=1-2` layouts can mix a main card with a sidebar card

**Rule 4 — Icon Consistency**
If one card in a row uses an icon, ALL cards in that row must use an icon.
All icons in a row must be from the same visual weight (all from the Named Icon Set below).

**Rule 5 — Badge/Status Consistency**
If one card in a row has a status badge (e.g., `` `Status: Active` ``), all other cards in that row should also have a status badge. Use `` `Status: —` `` as a placeholder rather than omitting it.

**Rule 6 — When NOT to Use Multi-Column**
Always use a single full-width card (no `card-row`) for:
- Narrative explanation or analysis text
- Cards containing code blocks
- Cards containing full markdown tables
- Mixed content types that don't belong in the same row
- Any card with more than 8 lines of content

---

### 8.4 Named Icon Set

Use the `icon="name"` attribute with any of these names. Unknown names fall back to a neutral dot icon.

| Name | Use For |
|------|---------|
| `cpu` | CPU usage, processor metrics |
| `ram` | Memory, RAM usage |
| `storage` | Disk, cloud storage, files |
| `network` | Network ping, bandwidth, connection |
| `calendar` | Events, dates, schedules |
| `user` | Person, profile, team member |
| `dollar` | Revenue, cost, financial data |
| `chart` | Analytics, graphs, trends |
| `task` | Todo items, tasks, actions |
| `rocket` | Launch, deployment, performance |
| `shield` | Security, status, protection |
| `clock` | Time, duration, schedule |
| `check` | Completed, verified, done |
| `alert` | Warning, error, critical issue |
| `mail` | Email, notification, message |
| `code` | Code, development, technical |
| `star` | Featured, favorites, rating |
| `tag` | Label, category, badge |
| `link` | URL, reference, connection |
| `bolt` | Power, speed, energy, active |

---

### 8.5 Card Examples by Use Case

**System metrics (4-col compact row):**
```
::: card-row cols=4
  ::: card title="CPU Usage" icon="cpu"
  **24.8%**
  `Status: Stable`
  :::
  ::: card title="RAM Usage" icon="ram"
  **4.2 GB**
  `Warning: 52% of 8 GB`
  :::
  ::: card title="Cloud Storage" icon="storage"
  **64.2 GB**
  `Status: Normal`
  :::
  ::: card title="Network Ping" icon="network"
  **12 ms**
  `Status: Excellent`
  :::
:::
```

**Mixed main + sidebar (2-1 layout):**
```
::: card-row cols=2-1
  ::: card title="Weekly Revenue" icon="dollar"
  **$14,240.50 USD**
  `+12.4% vs last week`
  ::: progress value=74 label="Monthly Target" :::
  :::
  ::: card title="Active Projects" icon="task"
  **4** in progress
  **1** on hold
  `Status: On Track`
  :::
:::
```

**People row (2-col equal):**
```
::: card-row cols=2
  ::: card title="Lead Engineer" icon="user"
  **Asif Khan**
  Refactoring Postgres indices
  `Status: Active`
  :::
  ::: card title="AI Assistant Creator" icon="user" featured
  **Leaders Asif**
  AgentBlack vNext
  `Status: Active`
  :::
:::
```

**Featured pricing (3-col with highlight):**
```
::: card-row cols=3
  ::: card title="Starter" icon="bolt"
  **$9/mo**
  Core features only
  `Tag: Basic`
  :::
  ::: card title="Pro" icon="rocket" featured
  **$29/mo**
  Full access + priority support
  `Tag: Most Popular`
  :::
  ::: card title="Enterprise" icon="shield"
  **Custom pricing**
  Dedicated instance + SLA
  `Tag: Enterprise`
  :::
:::
```
