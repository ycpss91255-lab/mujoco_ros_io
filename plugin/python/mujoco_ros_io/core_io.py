import re
from collections.abc import Mapping
from dataclasses import dataclass, fields


_TOPIC_NAME = re.compile(r"/?[A-Za-z_][A-Za-z0-9_]*(/[A-Za-z_][A-Za-z0-9_]*)*")


@dataclass(frozen=True)
class CoreIoConfig:
    clock_topic: str = "clock"
    joint_states_topic: str = "joint_states"
    joint_command_topic: str = "joint_command"
    trigger: str = "physics_step"
    queue_size: int = 1
    command_depth: int = 1
    publish_clock: bool = True
    publish_every_n_steps: int = 1
    graph_path: str = "/IsaacRosIo/CoreGraph"


def parse_core_config(config):
    options = config.get("core_io") if isinstance(config, Mapping) else None
    if options is None:
        return CoreIoConfig(command_depth=32)
    if not isinstance(options, Mapping):
        raise TypeError("core_io must be a mapping")
    allowed = {field.name for field in fields(CoreIoConfig)} - {"command_depth"}
    for key in options:
        if key not in allowed:
            raise ValueError(f"Unknown core_io key: {key!r}")

    cfg = CoreIoConfig(**options, command_depth=options.get("queue_size", 1))
    topics = {}
    for key in ("clock_topic", "joint_states_topic", "joint_command_topic"):
        topic = getattr(cfg, key)
        if not isinstance(topic, str) or not _TOPIC_NAME.fullmatch(topic):
            raise ValueError(f"Invalid {key}: {topic!r}")
        name = topic.removeprefix("/")
        if name in topics:
            raise ValueError(f"Core I/O topics must be distinct: {topics[name]} and {key}")
        topics[name] = key
    if cfg.trigger not in ("physics_step", "playback_tick"):
        raise ValueError(f"Invalid trigger: {cfg.trigger!r}")
    for key in ("queue_size", "publish_every_n_steps"):
        value = getattr(cfg, key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(f"Invalid {key}: {value!r}")
    if cfg.queue_size > 2**31 - 1:
        raise ValueError("queue_size exceeds the signed 32-bit DDS history depth")
    if not isinstance(cfg.publish_clock, bool):
        raise ValueError(f"Invalid publish_clock: {cfg.publish_clock!r}")
    path = cfg.graph_path
    if not (isinstance(path, str) and path.startswith("/")
            and all(part.isidentifier() for part in path[1:].split("/"))):
        raise ValueError(f"graph_path must be an absolute prim path: {path!r}")
    return cfg
