# rosmon_tui — Implementation Plan

## Project Overview

A terminal user interface (TUI) for monitoring ROS Noetic nodes and topics, built with Python + [Textual](https://textual.textualize.io/). Philosophy: **"rqt for the terminal"** — a dashboard-driven, keyboard-first TUI that replaces the need for 4+ terminal windows when debugging a ROS system over SSH. Modeled after `htop`, `lazygit`, and `btm`.

---

## Project Structure

```
rosmon_tui/
├── rosmon_tui/
│   ├── __init__.py
│   ├── __main__.py              # python -m rosmon_tui entry point
│   ├── app.py                   # Textual App class, CSS_PATH, BINDINGS, screen registry
│   │
│   ├── screens/
│   │   ├── __init__.py
│   │   ├── dashboard.py         # Main screen: multi-pane monitoring layout
│   │   ├── topic_detail.py      # Full-screen topic detail / message stream
│   │   └── service_caller.py    # Service call dialog (modal overlay)
│   │
│   ├── widgets/
│   │   ├── __init__.py
│   │   ├── node_panel.py        # Left: node list DataTable with status indicators
│   │   ├── topic_panel.py       # Center: topic list DataTable with Hz, type, pub/sub count
│   │   ├── detail_panel.py      # Right: context-sensitive detail panel (RichLog)
│   │   ├── message_viewer.py    # Streaming message display with type-aware formatting
│   │   ├── status_bar.py        # Bottom bar: ROS master URI, node/topic count, distro
│   │   ├── filter_input.py      # Search/filter Input widget
│   │   └── hz_sparkline.py      # Mini sparkline of Hz over time for selected topic
│   │
│   ├── ros/
│   │   ├── __init__.py
│   │   ├── bridge.py            # ROS graph state poller (uses rosgraph.Master, no init_node)
│   │   ├── topic_subscriber.py  # Manages rospy.Subscriber lifecycle for streaming topics
│   │   ├── hz_monitor.py        # ROSTopicHz wrapper for frequency tracking
│   │   └── service_proxy.py     # ServiceProxy wrapper with arg introspection
│   │
│   ├── models/
│   │   ├── __init__.py
│   │   └── ros_state.py         # Dataclass models for ROS state snapshots
│   │
│   └── style.tcss               # Textual CSS file — all layout, color, and theme
│
├── requirements.txt             # textual >= 0.41, rospy, rosgraph, rostopic, rosnode
├── setup.py                     # pip-installable package
├── PLAN.md                      # This file
└── README.md                    # Project overview, install, usage
```

---

## Features & User Experience

### Feature 1: Main Dashboard — Multi-Pane Layout

The primary screen is a 3-panel split. On launch, the user sees the full ROS graph at a glance.

```
┌──────────────────────────────────────────────────────────┐
│  rosmon_tui — ROS Noetic Monitor    master: ✓ 11311     │
├──────────┬──────────────────────────┬───────────────────┤
│  NODES   │  TOPICS                  │  DETAIL           │
│          │                          │                   │
│  ● /talker│ /chatter [std_msgs/Str] │ Node: /talker     │
│  ● /rosout│    Hz: 10.2  pubs: 1   │ Pubs: /chatter    │
│  ● /sim   │    subs: 1             │ Subs: (none)      │
│  ○ /dead  │ /tf [tf2_msgs/TFMsg]   │                   │
│          │    Hz: 100.1  pubs: 1   │                   │
│          │    subs: 3              │                   │
│          │ /cmd_vel [Twist]        │                   │
│          │    Hz: 0.0   pubs: 0    │                   │
│          │    subs: 1              │                   │
├──────────┴──────────────────────────┴───────────────────┤
│  Tab: focus  │ 1-4: layout  │  /: filter  │  q: quit   │
└──────────────────────────────────────────────────────────┘
```

**Panels:**

| Panel | Widget | Columns | Behavior |
|---|---|---|---|
| **Nodes** (left, ~25%) | `DataTable` | name, status, pub count, sub count | Status dots: ●=alive, ○=stale, ✕=dead. `Enter` to inspect. |
| **Topics** (center, ~45%) | `DataTable` | name, type, Hz, pubs, subs | Hz = median over last 100msgs. Color: green (>1), yellow (<1), red (=0). `Enter` to subscribe/stream. |
| **Detail** (right, ~30%) | `RichLog` | — | Context-sensitive: node info (pubs/subs/srvs) or topic detail (latest msg, connections) |

**Layout presets** (keys `1`–`4`):

| Key | Layout |
|---|---|
| `1` | Default — nodes + topics + detail |
| `2` | Topics-wide — topic panel spans full width (for heavy monitoring) |
| `3` | Nodes + full detail — for debugging a single node |
| `4` | Condensed overview — all panels visible with mini sparklines |

---

### Feature 2: Live Topic Streaming

Press `Enter` on a topic → the detail panel switches to message-stream mode. Messages arrive in real time, type-formatted.

```
┌─ Topic: /chatter [std_msgs/String] ──── Hz: 10.0 ──┐
│                                                      │
│ data: "hello world 42"                              │
│ ---                                                 │
│ data: "hello world 43"                              │
│ ---                                                 │
│ data: "hello world 44"                              │
│                                                      │
│ [PAUSED]  Space: pause  Esc: back                   │
└──────────────────────────────────────────────────────┘
```

**Behavior:**

- Press `Space` to pause/resume the stream
- Scroll back through history (last 1000 messages buffered)
- Type-aware formatting:
  - `std_msgs/*` — shown as labeled values
  - Numeric fields — get a sparkline next to the value
  - `sensor_msgs/Image` — show dimensions + encoding (not raw pixels — that's `rosshow`'s niche)
  - `geometry_msgs/*` — show vector magnitudes
  - All others — pretty-printed via `repr`
- Press `Esc` to return to detail view
- A `HzSparkline` widget in the panel header shows a rolling 60-second Hz chart using sparkline characters

**Implementation:**

- `TopicSubscriber` in `ros/topic_subscriber.py` creates a `rospy.Subscriber` with a deque buffer
- A `@work(thread=True)` worker polls the deque and posts `TopicMessage` events to the TUI
- Each message type registers a formatter; unknown types fall back to `repr`
- Buffer capped at 1000 messages, oldest evicted when full

---

### Feature 3: Topic & Node Filtering

Press `/` anywhere in the dashboard → a filter input appears at the top of the active panel.

- `DataTable` rows are filtered in real time as you type
- Matches against topic name / node name / type string
- `Esc` clears filter and returns to full list
- Case-insensitive substring matching (no fuzzy-finding dependencies needed initially)

---

### Feature 4: Node Inspection

Navigate to the Nodes panel, press `Enter` on a node → detail panel shows:

```
Node: /talker
────────────────────────────────────
Publications:
  /chatter [std_msgs/String]  (1 subscriber)
  /talker/status [std_msgs/Int32]  (0 subscribers)

Subscriptions: (none)

Services:
  /talker/get_loggers [roscpp/GetLoggers]
  /talker/set_logger [roscpp/SetLoggerLogger]

Parameters on /talker: (none)

Ping: 0.3ms    Uptime: 2h34m
```

**Data sources:**

- `rosnode.get_node_info_description()` → parsed for structured display
- `master.getSystemState()` → cross-referenced for pubs/subs/srvs for this node
- `rosnode.get_api_uri()` + node XML-RPC → PID, uptime
- `roscpp`-specific: `~get_loggers` service for logger level inspection

---

### Feature 5: Service Caller

Press `s` on a node that advertises services → a modal overlay appears:

```
┌─ Service: /talker/set_logger [roscpp/SetLogger] ──────┐
│                                                         │
│  logger: [rosmon_tui              ]                    │
│  level:  [Debug                    ▼]                  │
│                                                         │
│  [ CALL ]  [ESC: cancel]                               │
└─────────────────────────────────────────────────────────┘
```

- Argument fields are auto-generated from the `.srv` definition
- Basic types get `Input` widgets; enums get `Select` dropdowns
- `Enter` or button click → calls the service → response shown inline
- Error responses shown in red

**Implementation:**

- `rosservice`-style introspection: parse service args from the ROS service definition
- A `Screen` subclass pushed as a modal overlay (using Textual's screen stack)

---

### Feature 6: Status Bar & Health Signals

The bottom footer shows:

| Element | Color Logic |
|---|---|
| ROS master URI | Green if reachable, red if not (`rosgraph.is_master_online()`) |
| Node count | White |
| Topic count | White |
| ROS distro | Cyan (detected from env) |
| Active subscriptions | Yellow (e.g., "3 topics streaming") |
| Last refresh time | Dim white |

The status bar also serves as a keybinding legend (Textual's `Footer` does this automatically).

---

### Feature 7: Auto-Refresh & Reactive Updates

The dashboard feels alive. Node/topic lists update every 2 seconds without user action.

- A `set_interval(2.0, self.poll_ros_graph)` timer triggers a ROS graph poll
- Polling uses `rosgraph.Master` directly (**no** `init_node` required — avoids polluting the ROS graph with monitor nodes)
- Only rows that changed get updated (diff-based to avoid flicker)
- When `init_node` is needed (topic streaming, service calling), it's done once with `anonymous=True`

**Poll diff algorithm:**

```
Snapshot A → Snapshot B
  Topics added:    green flash
  Topics removed:  red flash (fade over 2s)
  Hz changed:      update cell in-place
  Node died:       status dot changes to ✕
```

---

### Feature 8: Keyboard-Driven Navigation

The entire app is keyboard-first. No mouse is required — every action has a keyboard binding.

| Key | Scope | Action |
|---|---|---|
| `Tab` / `Shift+Tab` | Global | Cycle focus between panels |
| `Ctrl+T` | Global | Focus topic table |
| `Ctrl+M` | Global | Focus message panel |
| `/` | Global | Open filter input |
| `Enter` | Topic panel | Subscribe to selected topic / submit filter |
| `Esc` | Global | Clear filter / unsubscribe from topic / return focus to topic table |
| `r` | Global | Force-refresh ROS graph |
| `Space` | Topic stream | Pause/resume message stream |
| `↑` / `↓` | Topic panel | Navigate topic rows |
| `↑` / `↓` | Message panel | Scroll message history |
| `q` | Global | Quit |

**Focus cycling order:** DataTable (topics) → RichLog (messages) → Input (filter) → Footer → DataTable

Panels have a visual focus indicator — the border highlights and the panel title colors change when a child widget is focused. Containers themselves are non-focusable, ensuring `Tab` only lands on interactive widgets.

---

## Architecture & Key Decisions

### 1. No `init_node` for polling

All graph snapshot queries go through `rosgraph.Master` XML-RPC calls. `init_node` is only called once when the user subscribes to a topic or calls a service. This means the TUI stays lightweight and doesn't pollute `/rosmon_tui_*` nodes into the ROS graph.

### 2. Thread workers for ROS

`rospy` is synchronous/blocking and not `asyncio`-native. All ROS interaction goes through `@work(thread=True)` workers that bridge into the Textual event loop via `call_from_thread()` or `post_message()` with custom `Message` subclasses.

### 3. Poll + Subscribe hybrid

| Path | Mechanism | Frequency |
|---|---|---|
| Node/topic lists | Polled via `set_interval` → `rosgraph.Master` XML-RPC | Every 2s |
| Topic message data | Pushed via `rospy.Subscriber` callback | As messages arrive |

The two paths are independent and non-blocking.

### 4. CSS-driven layout

Panel proportions, borders, colors, and responsive behavior live in `style.tcss`. Layout presets swap CSS classes or widget visibility. No hardcoded geometry.

### 5. Messages as the data layer

Custom Textual `Message` subclasses (`GraphUpdated`, `TopicMessage`, `ServiceResponse`) decouple the ROS workers from UI widgets. Workers post messages; widgets react via `on_X` handlers in a clean observer pattern.

---

## ROS API Reference

All ROS polling uses the following modules (all available in ROS Noetic):

| Module | Key Functions | init_node needed? |
|---|---|---|
| `rosgraph.masterapi.Master` | `getSystemState()`, `getTopicTypes()`, `lookupNode()`, `getPid()` | No |
| `rosgraph` | `get_master_uri()`, `is_master_online()` | No |
| `rosnode` | `get_node_names()`, `get_node_info_description()`, `get_api_uri()` | No |
| `rostopic` | `get_topic_list()`, `get_topic_type()`, `get_topic_class()`, `ROSTopicHz` | Yes (for subs) |
| `rospy` | `Subscriber`, `ServiceProxy`, `wait_for_message()`, `AnyMsg` | Yes (for subs/srvs) |

---

## Phased Build Plan

| Phase | What | Est. time |
|---|---|---|
| **P0** | Scaffold: `app.py`, `style.tcss`, `__main__.py`, `setup.py`, `requirements.txt`. App boots and shows empty dashboard 3-pane layout. | ~1h |
| **P1** | `ros/bridge.py` — ROS graph polling via `rosgraph.Master` API. `models/ros_state.py` — dataclass snapshots. | ~2h |
| **P2** | `NodePanel`, `TopicPanel`, `DetailPanel` widgets. Wire data from bridge into `DataTable` rows. Auto-refresh timer. | ~3h |
| **P3** | Filter input (`/` key). Cross-panel keyboard navigation. Layout presets. Status bar. | ~2h |
| **P4** | Topic streaming: `TopicSubscriber`, `MessageViewer`, type-aware formatters, `HzSparkline`, pause/resume. | ~4h |
| **P5** | Service caller screen: arg introspection, input rendering, call/response display. | ~2h |
| **P6** | Polish: diff-based table updates, color flashing on changes, stale-node detection, error handling for disconnected master, graceful `rospy` shutdown. | ~2h |
| **P7** | Testing: mock ROS master for unit tests, manual integration test with real `roscore`. | ~2h |

**Total: ~18h of focused dev time.**

---

## Future Opportunities (Post-MVP)

- **ROS graph visualization** — ASCII/Unicode diagram of node-topic connections (inspired by `rosgraph_tui`)
- **Bag recording** — Press `b` to start recording selected topics to a bag file
- **Parameter browser** — Tab or panel for parameter server read/write
- **Node lifecycle** — `rosnode kill` from the TUI with confirmation dialog
- **Multi-robot** — Connect to multiple ROS masters in separate tabbed screens
- **Launch file browser** — Scan workspace for `.launch` files, show and run them
- **Docker support** — Monitor ROS nodes running in Docker containers
