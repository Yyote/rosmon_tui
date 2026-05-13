# rosmon_tui

A terminal user interface (TUI) for monitoring ROS Noetic nodes and topics, built with [Textual](https://textual.textualize.io/).

Provides a live, interactive dashboard as a more ergonomic alternative to juggling `rostopic echo`, ` rostopic list`, `rosnode info`, and `rqt` in terminal-only environments.

## Features

- **Live topic monitor** — subscribe to any topic and view streaming messages in real time, with type-aware formatting
- **Node overview** — list all running nodes, their publishers, subscribers, and services
- **Topic browser** — inspect topic type, frequency, and latest message; filter by namespace
- **Service caller** — invoke ROS services with argument input directly from the TUI
- **Multi-pane layout** — resizable panels you can split, stack, or focus with keyboard shortcuts
- **Works over single SSH session** — no X forwarding or VNC needed; just SSH in and run it
- **Low overhead** — uses non-blocking `rospy` subscribers so it plays nicely with resource-constrained robots

## Requirements

- Python 3.8+
- ROS Noetic (with `rospy`)
- A running ROS core (`roscore` or `roslaunch`)

## Installation

```bash
# Clone the repo
git clone https://github.com/your-username/rosmon_tui.git
cd rosmon_tui

# Install dependencies
pip install -r requirements.txt
```

## Usage

```bash
# Make sure ROS core is running and your environment is sourced
source /opt/ros/noetic/setup.bash

# Launch the TUI
python -m rosmon_tui
```

### Keyboard shortcuts

| Key           | Action                   |
|---------------|--------------------------|
| `Tab`         | Cycle focus between panels |
| `1`–`4`       | Switch to preset layouts  |
| `/`           | Filter topic/node list    |
| `Enter`       | Inspect selected item     |
| `r`           | Refresh node list         |
| `q` / `Esc`   | Quit                      |

## Project layout

```
rosmon_tui/
├── rosmon_tui/          # Package source
│   ├── __init__.py
│   ├── __main__.py      # Entry point
│   ├── app.py           # Textual app definition
│   ├── screens/         # Screen/widget definitions
│   ├── ros/             # ROS bridge (rospy wrappers)
│   └── widgets/         # Reusable TUI widgets
├── requirements.txt
├── setup.py
└── README.md
```

## Why not rqt?

`rqt` is powerful but requires a display server (X11/Wayland). When you are SSH'd into a headless robot or a remote machine without GPU forwarding, `rqt` is unusable. `rosmon_tui` runs entirely in the terminal.

## License

MIT
