from types import MappingProxyType, SimpleNamespace
from unittest.mock import Mock

import mujoco
import pytest

import mujoco_ros_io


@pytest.fixture
def bridge(monkeypatch):
    factory = Mock()
    factory.return_value.commands.return_value = ([], None)
    monkeypatch.setattr(mujoco_ros_io, "Bridge", factory)
    return factory


def setup(config):
    model = mujoco.MjModel.from_xml_string("<mujoco/>")
    data = mujoco.MjData(model)
    return mujoco_ros_io.setup(model, data, config), model, data


@pytest.mark.parametrize(("config", "depth"), [
    (None, 32), (SimpleNamespace(core_io=False), 32), ({}, 32), ({"core_io": None}, 32),
    ({"core_io": {}}, 1),
])
def test_core_defaults(bridge, config, depth):
    plugin, model, data = setup(config)
    bridge.assert_called_once_with(False, {}, "joint_states", "joint_command", 1, "clock", depth)
    plugin.publish_step(model, data)
    bridge.return_value.publish_state.assert_called_once()


@pytest.mark.parametrize(("options", "error", "key"), [
    ({"queue_size": 2**70}, ValueError, "queue_size"),
    ([], TypeError, "core_io"),
    ({"unknown": 1}, ValueError, "unknown"),
    ({"clock_topic": 1}, ValueError, "clock_topic"),
    ({"joint_command_topic": "arm//cmd"}, ValueError, "joint_command_topic"),
    ({"joint_states_topic": "/1arm/state"}, ValueError, "joint_states_topic"),
    ({"clock_topic": "joint_states"}, ValueError, "clock_topic"),
    ({"joint_command_topic": "/joint_states"}, ValueError, "joint_command_topic"),
    ({"trigger": "timer"}, ValueError, "trigger"),
    ({"graph_path": "relative"}, ValueError, "graph_path"),
    ({"graph_path": "/bad-name"}, ValueError, "graph_path"),
    ({"publish_clock": 1}, ValueError, "publish_clock"),
    *[({key: value}, ValueError, key)
      for key in ("queue_size", "publish_every_n_steps") for value in (True, 0, -1, 1.5, "2")],
])
def test_invalid_core_io(bridge, options, error, key):
    with pytest.raises(error, match=key):
        setup({"core_io": options})
    bridge.assert_not_called()


def test_core_interval_and_reconfigure(bridge):
    options = MappingProxyType(dict(queue_size=5, publish_every_n_steps=2, publish_clock=False,
                                    trigger="playback_tick", graph_path="/Robot/Core"))
    plugin, model, data = setup(MappingProxyType({"core_io": options}))
    worker = bridge.return_value
    for index in range(1, 5):
        assert plugin.get_joint_commands() == {}
        plugin.publish_step(model, data)
        assert worker.commands.call_count == index
        assert worker.publish_state.call_count == index // 2
    replacement = mujoco.MjModel.from_xml_string("<mujoco/>")
    plugin.publish_step(replacement, mujoco.MjData(replacement))
    assert bridge.call_count == 2
    bridge.assert_called_with(False, {}, "joint_states", "joint_command", 5, None, 5)
