from __future__ import annotations

import time
import threading
from collections import deque
from typing import Optional, Callable

import rosgraph
import rostopic
import rosnode
import rospy

from rospy.msg import AnyMsg


STALE_TIMEOUT = 5.0


class TopicInfo:
    __slots__ = ("name", "msg_type", "hz", "publishers", "subscribers")

    def __init__(self, name: str, msg_type: str, hz: float, publishers: int, subscribers: int):
        self.name = name
        self.msg_type = msg_type
        self.hz = hz
        self.publishers = publishers
        self.subscribers = subscribers


def try_import_msg_class(msg_type: str):
    parts = msg_type.split("/")
    if len(parts) != 2:
        return None
    pkg, cls_name = parts
    try:
        mod = __import__(f"{pkg}.msg", fromlist=[cls_name])
        return getattr(mod, cls_name)
    except (ImportError, AttributeError):
        return None


def _format_value(val, indent: int) -> str:
    prefix = "  " * indent
    if val is None:
        return f"{prefix}None"
    if isinstance(val, (int, float, bool, str)):
        return f"{prefix}{val}"
    if hasattr(val, "_type"):
        return _format_ros_msg(val, indent)
    if hasattr(val, "secs"):
        return f"{prefix}{val.secs}.{val.nsecs:09d}"
    return f"{prefix}{repr(val)}"


def _format_ros_msg(msg, indent: int = 0) -> str:
    if getattr(msg, "_type", "") == "*":
        return "  " * indent + repr(msg)
    prefix = "  " * indent
    lines = []
    for slot in getattr(msg, "__slots__", []):
        val = getattr(msg, slot, "<missing>")
        lines.append(f"{prefix}{slot}: {_format_value(val, indent)}".rstrip())
    return "\n".join(lines)


def format_message(msg, _msg_type: str = "", indent: int = 0) -> str:
    if msg is None:
        return "  " * indent + "None"
    if isinstance(msg, (str, bytes, int, float, bool)):
        return "  " * indent + str(msg)
    if hasattr(msg, "_type"):
        return _format_ros_msg(msg, indent)
    return "  " * indent + repr(msg)


class RosBridge:
    def __init__(self):
        self._master: Optional[rosgraph.Master] = None
        self._master_online = False
        self._master_uri = ""
        self._lock = threading.Lock()
        self._hz_subs: dict[str, rospy.Subscriber] = {}
        self._msg_times: dict[str, tuple[float, float]] = {}
        self._ros_initialized = False

    @property
    def master_uri(self) -> str:
        return self._master_uri

    @property
    def is_online(self) -> bool:
        return self._master_online

    def _init_rospy(self) -> None:
        if self._ros_initialized:
            return
        try:
            rospy.init_node("rosmon_tui", anonymous=True, log_level=rospy.ERROR)
        except rospy.exceptions.ROSInitException:
            pass
        self._ros_initialized = True

    def _hz_callback(self, msg, topic: str) -> None:
        with self._lock:
            now = time.time()
            prev = self._msg_times.get(topic)
            if prev is None:
                self._msg_times[topic] = (now, now)
            else:
                self._msg_times[topic] = (prev[1], now)

    def _sync_hz_subscribers(self, active_topics: set[str]) -> None:
        for topic in list(self._hz_subs):
            if topic not in active_topics:
                self._hz_subs.pop(topic).unregister()
                self._msg_times.pop(topic, None)
        for topic in active_topics:
            if topic not in self._hz_subs:
                self._hz_subs[topic] = rospy.Subscriber(
                    topic, AnyMsg, self._hz_callback, callback_args=topic
                )

    def connect(self) -> None:
        uri = rosgraph.get_master_uri()
        self._master_uri = uri
        try:
            m = rosgraph.Master("/rosmon_tui")
            m.getPid()
            self._master = m
            self._master_online = True
            self._init_rospy()
        except Exception:
            self._master = None
            self._master_online = False

    def poll_graph(self) -> list[TopicInfo]:
        if not self._master_online or self._master is None:
            return []
        try:
            master = self._master
            pubs, subs, _ = master.getSystemState()
            topic_types = dict(master.getTopicTypes())

            all_topics: dict[str, set[str]] = {}
            for topic, nodes in pubs:
                all_topics.setdefault(topic, set()).update(nodes)
            for topic, nodes in subs:
                all_topics.setdefault(topic, set())

            pub_count_map: dict[str, int] = {}
            for topic, nodes in pubs:
                pub_count_map[topic] = len(nodes)
            sub_count_map: dict[str, int] = {}
            for topic, nodes in subs:
                sub_count_map[topic] = len(nodes)

            active = set(all_topics)
            self._sync_hz_subscribers(active)

            now = time.time()
            with self._lock:
                times = dict(self._msg_times)

            results = []
            for topic in sorted(active):
                ttype = topic_types.get(topic, "unknown")
                hz = 0.0
                pair = times.get(topic)
                if pair is not None:
                    prev, last = pair
                    delta = last - prev
                    if 0 < delta < STALE_TIMEOUT:
                        hz = 1.0 / delta
                results.append(
                    TopicInfo(
                        name=topic,
                        msg_type=ttype,
                        hz=hz,
                        publishers=pub_count_map.get(topic, 0),
                        subscribers=sub_count_map.get(topic, 0),
                    )
                )
            return results
        except Exception:
            self._master_online = False
            return []

    def shutdown(self) -> None:
        for sub in self._hz_subs.values():
            try:
                sub.unregister()
            except Exception:
                pass
        self._hz_subs.clear()
        self._msg_times.clear()
        self._master = None
        self._master_online = False
        if self._ros_initialized:
            try:
                rospy.signal_shutdown("rosmon_tui shutting down")
            except Exception:
                pass


class TopicSubscriber:
    def __init__(self, callback: Callable[[str], None]):
        self._callback = callback
        self._sub: Optional[rospy.Subscriber] = None
        self._topic_name: str = ""
        self._buffer: deque = deque(maxlen=500)
        self._running = False
        self._paused = False
        self._hz_samples: deque = deque(maxlen=60)
        self._last_msg_time: Optional[float] = None

    @property
    def topic_name(self) -> str:
        return self._topic_name

    @property
    def is_subscribed(self) -> bool:
        return self._sub is not None

    @property
    def is_paused(self) -> bool:
        return self._paused

    @property
    def hz_samples(self) -> list[float]:
        return list(self._hz_samples)

    def _ros_callback(self, msg) -> None:
        now = time.time()
        if self._last_msg_time is not None:
            delta = now - self._last_msg_time
            if delta > 0:
                self._hz_samples.append(1.0 / delta)
        self._last_msg_time = now
        formatted = format_message(msg, self._topic_name)
        self._buffer.append(formatted)
        if not self._paused and self._running:
            self._callback(formatted)

    def subscribe(self, topic_name: str, msg_type_str: str = "") -> None:
        self.unsubscribe()
        self._topic_name = topic_name
        self._buffer.clear()
        self._hz_samples.clear()
        self._last_msg_time = None
        self._paused = False

        msg_class = try_import_msg_class(msg_type_str) if msg_type_str else None
        if msg_class is None:
            msg_class = AnyMsg

        self._sub = rospy.Subscriber(topic_name, msg_class, self._ros_callback)
        self._running = True

    def unsubscribe(self) -> None:
        self._running = False
        if self._sub is not None:
            self._sub.unregister()
            self._sub = None
        self._topic_name = ""
        self._buffer.clear()

    def toggle_pause(self) -> bool:
        self._paused = not self._paused
        return self._paused

    def get_buffer(self) -> list[str]:
        return list(self._buffer)

    def shutdown(self) -> None:
        self.unsubscribe()
