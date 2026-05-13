from __future__ import annotations

from collections import deque

from textual.app import App, ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Header, Footer, DataTable, RichLog, Static, Sparkline, Input
from textual.binding import Binding

from .ros_bridge import RosBridge, TopicSubscriber, TopicInfo


class NonFocusVerticalScroll(VerticalScroll):
    can_focus = False


class RosmonApp(App):
    CSS_PATH = "style.tcss"

    BINDINGS = [
        Binding("q", "quit", "Quit", show=True, priority=True),
        Binding("slash", "focus_filter", "Filter", show=True),
        Binding("escape", "escape_key", "", show=False, priority=True),
        Binding("space", "toggle_pause", "Pause", show=True),
        Binding("r", "refresh", "Refresh", show=True),
        Binding("enter", "select", "", show=False, priority=True),
        Binding("ctrl+t", "focus_topics", "Topics", show=True),
        Binding("ctrl+m", "focus_messages", "Messages", show=True),
        Binding("tab", "focus_next", "Next", show=True),
        Binding("shift+tab", "focus_previous", "Prev", show=True),
    ]

    def __init__(self):
        super().__init__()
        self._bridge = RosBridge()
        self._subscriber = TopicSubscriber(self._on_topic_message)
        self._topic_data: list[TopicInfo] = []
        self._hz_window: deque = deque(maxlen=60)
        self._filter_active = False

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal():
            with NonFocusVerticalScroll(id="topic-panel"):
                yield DataTable(id="topic-table", cursor_type="row")
            with NonFocusVerticalScroll(id="message-panel"):
                yield Static(id="message-header")
                yield Sparkline(id="hz-sparkline", summary_function=max)
                yield RichLog(id="message-log", highlight=True, markup=True)
        yield Input(id="filter-input", placeholder="Filter topics...")
        yield Footer()

    def on_mount(self) -> None:
        self._bridge.connect()
        table = self.query_one("#topic-table", DataTable)
        table.add_columns("Topic", "Type", "Hz", "Pub", "Sub")
        self._update_status_bar()
        self.set_interval(2.0, self._poll_ros_graph)
        self._poll_ros_graph()
        self._update_message_header()
        self.query_one("#topic-table", DataTable).focus()

    def action_quit(self) -> None:
        self._subscriber.shutdown()
        self._bridge.shutdown()
        self.exit()

    def action_focus_next(self) -> None:
        self.screen.focus_next()

    def action_focus_previous(self) -> None:
        self.screen.focus_previous()

    def action_focus_topics(self) -> None:
        self.query_one("#topic-table", DataTable).focus()

    def action_focus_messages(self) -> None:
        self.query_one("#message-log", RichLog).focus()

    def _update_status_bar(self) -> None:
        online = self._bridge.is_online
        uri = self._bridge.master_uri
        header = self.query_one(Header)
        if online:
            header.tall = False
            header.sub_title = f"ROS master: {uri}  |  {len(self._topic_data)} topics"
        else:
            header.tall = False
            header.sub_title = "[DISCONNECTED]"

    def _poll_ros_graph(self) -> None:
        if not self._bridge.is_online:
            self._bridge.connect()
            if not self._bridge.is_online:
                self._update_status_bar()
                return

        topics = self._bridge.poll_graph()
        if not topics:
            return

        self._topic_data = topics
        table = self.query_one("#topic-table", DataTable)

        selected_topic = None
        if table.cursor_row is not None and table.row_count:
            selected_topic = table.get_row_at(table.cursor_row)[0]

        table.clear()

        filter_input = self.query_one("#filter-input", Input)
        filter_text = filter_input.value.lower() if self._filter_active else ""

        for t in topics:
            if filter_text and filter_text not in t.name.lower() and filter_text not in t.msg_type.lower():
                continue
            hz_str = f"{t.hz:.1f}" if t.hz > 0 else "-"
            table.add_row(t.name, t.msg_type, hz_str, str(t.publishers), str(t.subscribers))
            idx = table.row_count - 1
            if selected_topic and t.name == selected_topic:
                table.move_cursor(row=idx)

        if table.row_count and table.cursor_row is None:
            table.move_cursor(row=0)

        self._update_status_bar()

    def _update_message_header(self) -> None:
        header = self.query_one("#message-header", Static)
        if self._subscriber.is_subscribed:
            paused = " [PAUSED]" if self._subscriber.is_paused else ""
            hz = 0.0
            samples = self._subscriber.hz_samples
            if samples:
                hz = sum(samples) / len(samples)
            header.update(f"Topic: {self._subscriber.topic_name}  —  {hz:.1f} Hz{paused}")
        else:
            header.update("Select a topic and press Enter to stream")

    def _on_topic_message(self, formatted: str) -> None:
        if not self._subscriber.is_paused:
            log = self.query_one("#message-log", RichLog)
            log.write(formatted)
            log.write("---")
            self._update_message_header()
            self._update_hz_sparkline()

    def _update_hz_sparkline(self) -> None:
        samples = self._subscriber.hz_samples
        if samples:
            sparkline = self.query_one("#hz-sparkline", Sparkline)
            sparkline.data = list(samples)

    def action_focus_filter(self) -> None:
        inp = self.query_one("#filter-input", Input)
        inp.display = "block"
        inp.focus()
        self._filter_active = True

    def action_escape_key(self) -> None:
        if self._filter_active:
            inp = self.query_one("#filter-input", Input)
            inp.value = ""
            inp.display = "none"
            self._filter_active = False
            self._poll_ros_graph()
            self.query_one("#topic-table", DataTable).focus()
        elif self._subscriber.is_subscribed:
            self._subscriber.unsubscribe()
            log = self.query_one("#message-log", RichLog)
            log.clear()
            self._update_message_header()
            sparkline = self.query_one("#hz-sparkline", Sparkline)
            sparkline.data = []
            self.query_one("#topic-table", DataTable).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self._poll_ros_graph()
        self.query_one("#topic-table", DataTable).focus()

    def on_input_changed(self, event: Input.Changed) -> None:
        self._poll_ros_graph()

    def action_toggle_pause(self) -> None:
        if self._subscriber.is_subscribed:
            self._subscriber.toggle_pause()
            self._update_message_header()

    def action_refresh(self) -> None:
        self._poll_ros_graph()

    def action_select(self) -> None:
        table = self.query_one("#topic-table", DataTable)
        row = table.cursor_row
        if row is None:
            if table.row_count:
                table.move_cursor(row=0)
                row = table.cursor_row
            if row is None:
                return

        topic_name = table.get_row_at(row)[0]
        msg_type = table.get_row_at(row)[1]

        log = self.query_one("#message-log", RichLog)
        log.clear()

        self._subscriber.subscribe(topic_name, msg_type)
        self._update_message_header()
        self._hz_window.clear()
        sparkline = self.query_one("#hz-sparkline", Sparkline)
        sparkline.data = []

        for msg in self._subscriber.get_buffer():
            log.write(msg)
            log.write("---")

        table.focus()
