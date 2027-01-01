import re
import shlex
from dataclasses import dataclass

from .core_io import _TOPIC_NAME


SUFFIXES = {
    "rgb": "image_raw",
    "depth": "image_raw",
    "lidar_2d": "scan",
    "lidar_3d": "points",
    "imu": "data",
}
_CAMERAS = {"rgb": "_color", "depth": "_depth"}
_TYPES = {"rgb": "Image", "depth": "Image", "lidar_2d": "LaserScan", "lidar_3d": "PointCloud2", "imu": "Imu"}
_LIDAR = {"lidar_2d", "lidar_3d"}


_ESCAPES = {"\\": r"\\", "\n": r"\n", "\t": r"\t", "\r": r"\r", "\u2028": r"\u2028", "\u2029": r"\u2029"}


def _error(message):
    escaped = re.sub(
        r"[\\\x00-\x1f\x7f-\x9f\u2028\u2029]",
        lambda match: _ESCAPES.get(match[0], f"\\x{ord(match[0]):02x}"),
        message,
    )
    raise SystemExit(f"ros_io error: {escaped}")


def absolute(topic, namespace=""):
    return topic if topic.startswith("/") else f"{namespace}/{topic}"


@dataclass(frozen=True)
class SensorConfig:
    node_name: str
    namespace: str
    overrides: dict[str, str]
    remaps: dict[str, str]

    def remap(self, topic):
        return self.remaps.get(absolute(topic, self.namespace), topic)

    def resolve_core(self, core):
        sources = {
            "clock_topic": absolute(core.clock_topic),
            "joint_states_topic": absolute(core.joint_states_topic),
            "joint_command_topic": absolute(core.joint_command_topic),
            "cmd_vel": "/cmd_vel",
            "tf": "/tf",
            "tf_static": "/tf_static",
        }
        resolved = {}
        topics = {}
        for key, source in sources.items():
            topic = absolute(self.remap(source), self.namespace)
            _reserve(topics, topic, "/" + key.removesuffix("_topic"))
            resolved[key] = topic
        return resolved, topics


def _reserve(topics, topic, source):
    if topic in topics:
        _error(f"topic collision at {topic} between {topics[topic]} and {source}")
    topics[topic] = source


def parse_ros_args(value):
    try:
        args = shlex.split(value)
    except ValueError as error:
        _error(f"invalid MJ_ROS_ARGS: {error}")
    if args and (args[0] != "--ros-args" or len(args) % 2 != 1):
        _error("MJ_ROS_ARGS expects --ros-args followed by -r or -p assignments")
    node_name = None
    namespace = None
    overrides = {}
    rules = []
    for option, assignment in zip(args[1::2], args[2::2]):
        invalid = f"invalid MJ_ROS_ARGS assignment {option} {assignment}"
        key, _, target = assignment.partition(":=")
        if option == "-r" and key == "__ns":
            if target != "/" and not (target.startswith("/") and _TOPIC_NAME.fullmatch(target)):
                _error(invalid)
            if namespace is None:
                namespace = target.rstrip("/")
        elif option == "-r" and key in ("__node", "__name"):
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", target):
                _error(invalid)
            if node_name is None:
                node_name = target
        elif option == "-r" and _TOPIC_NAME.fullmatch(key) and _TOPIC_NAME.fullmatch(target):
            rules.append((key, target))
        elif option == "-p" and key.startswith("topics."):
            if not target.startswith("/") or not _TOPIC_NAME.fullmatch(target):
                _error(invalid)
            overrides[key.removeprefix("topics.")] = target
        else:
            _error(invalid)
    namespace = namespace or ""
    remaps = {}
    for key, target in rules:
        remaps.setdefault(absolute(key, namespace), target)
    return SensorConfig(node_name or "mujoco_ros_io", namespace, overrides, remaps)


def sensor_specs(sources, config, core_topics):
    topics = core_topics.copy()
    overrides = config.overrides.copy()
    frames = {}
    specs = []
    for name, kind, _ in sources:
        if kind not in SUFFIXES:
            continue
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            _error(f"invalid sensor frame '{name}'")
        frame = name + _CAMERAS.get(kind, "")
        kinds = frames.setdefault(frame, set())
        if kinds and (kind in kinds or kind not in _LIDAR or not kinds <= _LIDAR):
            _error(f"duplicate sensor frame {frame}")
        kinds.add(kind)
        key = frame
        if kind in _LIDAR:
            if frame in overrides:
                _error(f"use topics.{frame}.scan or topics.{frame}.points for LiDAR {frame}")
            key = f"{frame}.{SUFFIXES[kind]}"
        topic = overrides.pop(key, f"{frame}/{SUFFIXES[kind]}")
        info = None
        if kind in _CAMERAS:
            info = config.remap(topic.rsplit("/", 1)[0] + "/camera_info")
        topic = config.remap(topic)
        _reserve(topics, absolute(topic, config.namespace), f"{key} ({_TYPES[kind]})")
        if info is not None:
            _reserve(topics, absolute(info, config.namespace), f"{key} (CameraInfo)")
        specs.append((name, kind, topic, frame, info))
    if overrides:
        keys = ", ".join(f"'{key}'" for key in sorted(overrides))
        _error(f"unknown sensor overrides [{keys}]")
    return specs
