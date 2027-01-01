import asyncio
import logging
import os
import re
import subprocess
import sys
import time
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import Mock

import mujoco
import numpy as np
import pytest
import rclpy
from geometry_msgs.msg import Twist
from mj_devkit.io import attach_io, load_io_plugin
from mj_devkit.output import OutputHub, setup_output
from rclpy.duration import Duration
from rclpy.executors import SingleThreadedExecutor
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from rosgraph_msgs.msg import Clock
from sensor_msgs.msg import CameraInfo, Image, JointState


SHARED_NAMES = {"color": "cam_color", "depth": "cam_depth", "lidar": "lidar", "imu": "imu"}


@pytest.fixture
def peer(monkeypatch):
    monkeypatch.setenv("ROS_DOMAIN_ID", "73")
    monkeypatch.setenv("ROS_AUTOMATIC_DISCOVERY_RANGE", "LOCALHOST")
    context = rclpy.Context()
    rclpy.init(context=context)
    node = rclpy.create_node("plugin_test", context=context)
    executor = SingleThreadedExecutor(context=context)
    executor.add_node(node)
    try:
        yield node
    finally:
        executor.shutdown()
        node.destroy_node()
        rclpy.shutdown(context=context)


def wait_for(peer, predicate, step):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and not predicate():
        step()
        peer.executor.spin_once(timeout_sec=0.02)
    assert predicate()


@pytest.mark.parametrize("unsupported_gain", ['gaintype="affine" gainprm="1 1"', 'gainprm="2"'])
def test_hook_round_trip(monkeypatch, peer, capfd, unsupported_gain):
    monkeypatch.setenv("MJ_IO_PLUGIN", "mujoco_ros_io:setup")
    assert load_io_plugin().__name__ == "setup"
    model = mujoco.MjModel.from_xml_string(f"""
        <mujoco>
          <worldbody>
            <camera name="camera" fovy="90"/>
            <body><joint name="p"/><geom size=".1"/></body>
            <body><joint name="v"/><geom size=".1"/></body>
            <body><joint name="e"/><geom size=".1"/></body>
            <body><joint name="unsupported"/><geom size=".1"/></body>
          </worldbody>
          <actuator>
            <position joint="p" kp="5"/>
            <velocity joint="v" kv="5"/>
            <motor joint="e"/>
            <general joint="unsupported" {unsupported_gain}/>
            <general joint="p" gainprm="5" biastype="affine" biasprm="0 -3 0"/>
            <position joint="p" kp="5" timeconst=".1" gear="2"/>
            <motor joint="e" gear="-2"/>
          </actuator>
        </mujoco>
    """)
    data = mujoco.MjData(model)
    sim = SimpleNamespace(model=model, data=data, config=SimpleNamespace(chassis=None))
    clocks, joints, images, calibrations = [], [], [], []
    qos = QoSProfile(depth=1)
    peer.create_subscription(Clock, "/clock", clocks.append, qos)
    peer.create_subscription(JointState, "/joint_states", joints.append, qos)
    peer.create_subscription(Image, "/camera_color/image_raw", images.append, qos)
    peer.create_subscription(CameraInfo, "/camera_color/camera_info", calibrations.append, qos)
    command = peer.create_publisher(JointState, "/joint_command", qos)
    pixels = np.arange(18, dtype=np.uint8).reshape(2, 3, 3)
    hub = OutputHub((("camera", "rgb", lambda: pixels),), lambda: None)
    sim.output = hub
    with ExitStack() as cleanup:
        attach_io(sim, cleanup.callback)
        assert callable(sim.apply_io_commands)
        publisher = sim.publisher
        msg = JointState(
            name=["unsupported", "p", "v", "e"],
            position=[0.1] * 4,
            velocity=[0.2] * 4,
            effort=[0.3] * 4,
        )

        def step():
            command.publish(msg)
            sim.apply_io_commands()
            mujoco.mj_step(model, data)
            sim.publish_step(model, data)

        topics = ("/clock", "/joint_states", "/camera_color/image_raw", "/camera_color/camera_info")
        wait_for(peer, lambda: command.get_subscription_count() == 1
                 and all(peer.count_publishers(topic) == 1 for topic in topics), lambda: None)
        started = time.monotonic()
        for effort in (0.3, 0.4, 0.5):
            msg.effort = [effort] * 4
            wait_for(peer, lambda: np.allclose(data.ctrl, [0.1, 0.2, effort, 0.0, 0.0, 0.1, effort]), step)
        warning = "ignoring command to joint unsupported: unsupported actuator"
        warnings = capfd.readouterr().err.count(warning)
        assert 1 <= warnings <= 1 + int(time.monotonic() - started)
        wait_for(peer, lambda: clocks and joints and images and calibrations,
                 lambda: hub.step(data.time))

        def stamp(message):
            return message.header.stamp.sec, message.header.stamp.nanosec
        assert joints[-1].name == ["p", "v", "e", "unsupported"]
        assert len(joints[-1].effort) == 4
        assert joints[-1].header.stamp.nanosec > 0
        by_stamp = {stamp(message): message for message in calibrations}
        image = next(message for message in reversed(images) if stamp(message) in by_stamp)
        assert (image.encoding, image.height, image.width, image.step) == ("rgb8", 2, 3, 9)
        assert image.header.frame_id == "camera_color"
        assert bytes(image.data) == pixels.tobytes()
        calibration = by_stamp[stamp(image)]
        assert calibration.header.frame_id == image.header.frame_id
        assert (calibration.k[0], calibration.k[2], calibration.k[5]) == pytest.approx((1, 1.5, 1))
    assert not hub.subscribers
    assert sim.publisher is None
    assert sim.apply_io_commands is None
    publisher.close()


def test_partial_joint_commands_before_one_step(monkeypatch, peer):
    monkeypatch.setenv("MJ_IO_PLUGIN", "mujoco_ros_io:setup")
    model = mujoco.MjModel.from_xml_string("""
        <mujoco>
          <worldbody>
            <body><joint name="a"/><geom size=".1"/></body>
            <body><joint name="b"/><geom size=".1"/></body>
          </worldbody>
          <actuator><position joint="a"/><position joint="b"/></actuator>
        </mujoco>
    """)
    data = mujoco.MjData(model)
    sim = SimpleNamespace(model=model, data=data, config=SimpleNamespace(chassis=None))
    first = peer.create_publisher(JointState, "/joint_command", 32)
    second = peer.create_publisher(JointState, "/joint_command", 1)
    with ExitStack() as cleanup:
        attach_io(sim, cleanup.callback)
        wait_for(peer, lambda: first.get_subscription_count() == second.get_subscription_count() == 1,
                 lambda: None)
        for index, (publisher, name) in enumerate(((first, "a"), (second, "b"))):
            warmup = JointState(name=[name], position=[0.5])

            def step():
                publisher.publish(warmup)
                sim.apply_io_commands()

            wait_for(peer, lambda: data.ctrl[index] == 0.5, step)
        time.sleep(0.05)
        sim.apply_io_commands()
        data.ctrl[:] = 0
        for publisher, name, value in ((first, "a", 0.1), (second, "b", 0.2)):
            publisher.publish(JointState(name=[name], position=[value]))
            assert publisher.wait_for_all_acked(Duration(seconds=2))
            time.sleep(0.05)
        sim.publish_step(model, data)
        assert data.ctrl == pytest.approx([0.0, 0.0])
        sim.apply_io_commands()
        assert data.ctrl == pytest.approx([0.1, 0.2])
        data.ctrl[:] = 0
        sim.apply_io_commands()
        assert data.ctrl == pytest.approx([0.0, 0.0])

        first.publish(JointState(name=["a"], position=[0.3]))
        first.publish(JointState(name=["b"], position=[0.4]))
        assert first.wait_for_all_acked(Duration(seconds=2))
        time.sleep(0.05)
        sim.apply_io_commands()
        assert data.ctrl == pytest.approx([0.3, 0.4])


@pytest.fixture
def warehouse_model():
    return chassis_model()


def chassis_model(extra_body="", sensors=""):
    return mujoco.MjModel.from_xml_string(f"""
        <mujoco>
          <worldbody>
            <camera name="robot_camera"/>
            {extra_body}
            <body name="robot_left_wheel" pos="0 .2 0">
              <joint name="left"/><geom size=".1"/>
            </body>
            <body name="robot_right_wheel" pos="0 -.2 0">
              <joint name="right"/><geom size=".1"/>
            </body>
          </worldbody>
          {sensors}
          <actuator>
            <velocity name="robot_left_wheel_drive" joint="left" ctrlrange="-7 9"/>
            <velocity name="robot_right_wheel_drive" joint="right" ctrlrange="-8 10"/>
          </actuator>
        </mujoco>
    """)


def test_warehouse_twist_timeout(monkeypatch, peer, warehouse_model):
    monkeypatch.setenv("MJ_IO_PLUGIN", "mujoco_ros_io:setup")
    model = warehouse_model
    data = mujoco.MjData(model)
    sim = SimpleNamespace(model=model, data=data, config=SimpleNamespace(chassis=None))
    publisher = peer.create_publisher(Twist, "/cmd_vel", 1)
    twist = Twist()
    twist.linear.x = 0.4
    twist.angular.z = 0.4
    with ExitStack() as cleanup:
        attach_io(sim, cleanup.callback)

        data.ctrl[:] = 1
        sim.publish_step(model, data)
        assert data.ctrl == pytest.approx([1.0, 1.0])
        sim.apply_io_commands()
        assert data.ctrl == pytest.approx([0.0, 0.0])

        wait_for(peer, lambda: publisher.get_subscription_count() == 1, lambda: None)
        wait_for(peer, lambda: peer.count_subscribers("/joint_command") == 1, lambda: None)
        def step():
            publisher.publish(twist)
            sim.apply_io_commands()

        wait_for(peer, lambda: np.allclose(data.ctrl, [4.0, 6.0]), step)
        deadline = time.monotonic() + 0.1
        while time.monotonic() < deadline:
            peer.executor.spin_once(timeout_sec=0.02)
            sim.apply_io_commands()
        data.time = 0.49
        sim.apply_io_commands()
        assert data.ctrl == pytest.approx([4.0, 6.0])
        data.time = 0.5
        sim.apply_io_commands()
        assert data.ctrl == pytest.approx([0.0, 0.0])
        data.ctrl[:] = 2
        sim.apply_io_commands()
        assert data.ctrl == pytest.approx([0.0, 0.0])


@pytest.mark.parametrize(
    ("linear", "angular", "expected"),
    [
        pytest.param(0.0, 6.0, [-7.0, 10.0], id="left-low-right-high"),
        pytest.param(0.0, -6.0, [9.0, -8.0], id="left-high-right-low"),
        pytest.param(0.4, 0.4, [4.0, 6.0], id="in-range"),
    ],
)
def test_warehouse_twist_clamps_wheel_ctrlrange(
    monkeypatch, peer, warehouse_model, linear, angular, expected
):
    monkeypatch.setenv("MJ_IO_PLUGIN", "mujoco_ros_io:setup")
    model = warehouse_model
    data = mujoco.MjData(model)
    sim = SimpleNamespace(model=model, data=data, config=SimpleNamespace(chassis=None))
    publisher = peer.create_publisher(Twist, "/cmd_vel", 1)
    twist = Twist()
    twist.linear.x = linear
    twist.angular.z = angular
    with ExitStack() as cleanup:
        attach_io(sim, cleanup.callback)
        wait_for(peer, lambda: publisher.get_subscription_count() == 1, lambda: None)

        def step():
            publisher.publish(twist)
            sim.apply_io_commands()

        wait_for(peer, lambda: np.any(data.ctrl != 0), step)
        assert data.ctrl == pytest.approx(expected)


def test_sensor_frames_from_output_hub(monkeypatch, peer):
    from sensor_msgs.msg import Imu, LaserScan, PointCloud2

    monkeypatch.setenv("MJ_IO_PLUGIN", "mujoco_ros_io:setup")
    model = mujoco.MjModel.from_xml_string("""
        <mujoco><worldbody><body name="lidar" pos="1 2 3">
            <geom size=".1"/>
        </body></worldbody></mujoco>
    """)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    depth = np.array([[1.5, np.inf]], dtype=np.float32)
    ranges = np.array([2.0, -1.0, 3.0], dtype=np.float32)
    angles = np.array([0.5, 0.0, -0.5], dtype=np.float32)
    points = np.array([[2.0, 4.0, 6.0]], dtype=np.float32)
    vectors = dict(orientation=[1.0, 0.0, 0.0, 0.0], ang_vel=[0.1, 0.2, 0.3],
                   lin_acc=[0.0, 0.0, 9.81])
    hub = OutputHub((
        ("camera", "depth", lambda: depth),
        ("lidar", "lidar_2d", lambda: dict(ranges=ranges, angles=angles)),
        ("lidar", "lidar_3d", lambda: points),
        ("imu", "imu", lambda: vectors),
    ), lambda: None)
    config = SimpleNamespace(chassis=None)
    sim = SimpleNamespace(model=model, data=data, config=config)
    received = {}
    sensors = (
        (Image, "depth", "/camera_depth/image_raw"),
        (CameraInfo, "info", "/camera_depth/camera_info"),
        (LaserScan, "scan", "/lidar/scan"),
        (PointCloud2, "cloud", "/lidar/points"),
        (Imu, "imu", "/imu/data"),
    )
    for msg, name, topic in sensors:
        peer.create_subscription(msg, topic, lambda frame, *, key=name: received.update({key: frame}), 1)

    sim.output = hub
    with ExitStack() as cleanup:
        attach_io(sim, cleanup.callback)
        wait_for(peer, lambda: len(received) == len(sensors), lambda: hub.step(1.25))
        for _, _, topic in sensors:
            endpoint, = peer.get_publishers_info_by_topic(topic)
            qos = endpoint.qos_profile
            assert qos.reliability == ReliabilityPolicy.RELIABLE, topic
            assert qos.durability == DurabilityPolicy.VOLATILE, topic
            if qos.history != HistoryPolicy.UNKNOWN:
                assert (qos.history, qos.depth) == (HistoryPolicy.KEEP_LAST, 10), topic
        image, scan, cloud, imu = (received[name] for name in ("depth", "scan", "cloud", "imu"))
        assert (image.encoding, image.step) == ("32FC1", 8)
        assert image.header.frame_id == received["info"].header.frame_id == "camera_depth"
        assert bytes(image.data) == depth.tobytes()
        assert scan.header.frame_id == "lidar"
        assert (scan.angle_min, scan.angle_increment, scan.angle_max) == pytest.approx((-0.5, 0.5, 0.5))
        assert list(scan.ranges) == [3.0, np.inf, 2.0]
        assert cloud.header.frame_id == scan.header.frame_id
        assert np.frombuffer(bytes(cloud.data), dtype=np.float32) == pytest.approx([1.0, 2.0, 3.0])
        assert imu.header.frame_id == "imu"
        assert (imu.header.stamp.sec, imu.header.stamp.nanosec) == (1, 250_000_000)
        assert imu.orientation.w == 1
        assert imu.linear_acceleration.z == pytest.approx(9.81)


@pytest.mark.parametrize("orientation_fields", [
    pytest.param({"orientation": None}, id="none"),
    pytest.param({}, id="missing"),
])
def test_imu_without_orientation(monkeypatch, peer, orientation_fields):
    from mj_devkit import output
    from sensor_msgs.msg import Imu

    monkeypatch.setenv("MJ_IO_PLUGIN", "mujoco_ros_io:setup")
    monkeypatch.setitem(output._NORMALIZERS, "imu", lambda reading: reading)
    model = mujoco.MjModel.from_xml_string("<mujoco/>")
    hub = OutputHub((
        ("imu", "imu", lambda: {
            "lin_acc": [0, 0, 9.81], "ang_vel": [0.1, 0.2, 0.3], **orientation_fields,
        }),
    ), lambda: None)
    sim = SimpleNamespace(model=model, data=mujoco.MjData(model),
                          config=SimpleNamespace(chassis=None), output=hub)
    received = []
    peer.create_subscription(Imu, "/imu/data", received.append, 1)
    with ExitStack() as cleanup:
        attach_io(sim, cleanup.callback)
        wait_for(peer, lambda: bool(received), lambda: hub.step(1.25))
        imu = received[0]
        q = imu.orientation
        assert (q.x, q.y, q.z, q.w) == (0, 0, 0, 0)
        assert imu.orientation_covariance[0] == -1
        assert imu.linear_acceleration.z == pytest.approx(9.81)
        assert imu.angular_velocity.x == pytest.approx(0.1)


def discovery_model(active):
    motor = '<motor joint="drive"/>' if active else ""
    return mujoco.MjModel.from_xml_string(f"""
        <mujoco>
          <worldbody>
            <body><joint name="idle"/><geom size=".1"/></body>
            <body><joint type="slide"/><geom size=".1"/></body>
            <body><joint name="drive"/><geom size=".1"/></body>
            <body><joint name="other"/><geom size=".1"/></body>
            <body><joint name="ball" type="ball"/><geom size=".1"/></body>
          </worldbody>
          <actuator>
            <general joint="drive" gainprm="2"/>
            <general joint="other" gainprm="2"/>
            {motor}
          </actuator>
        </mujoco>
    """)


def discovery_warnings(active):
    unsupported = "other" if active else "drive, other"
    return [
        "Joints without actuators: idle, joint_1",
        f"Joints with only unsupported actuator modes: {unsupported}",
    ]


@pytest.fixture
def joint_log(monkeypatch, caplog):
    logger = logging.getLogger("mujoco_ros_io")
    monkeypatch.setattr(logger, "handlers", [caplog.handler])
    monkeypatch.setattr(logger, "propagate", False)
    return caplog


def test_joint_discovery_on_reload(monkeypatch, joint_log):
    import mujoco_ros_io

    bridge = Mock()
    bridge.return_value.commands.return_value = ([], None)
    monkeypatch.setattr(mujoco_ros_io, "Bridge", bridge)
    plugin = None
    for active in (False, True, False):
        joint_log.clear()
        model = discovery_model(active)
        data = mujoco.MjData(model)
        if plugin is None:
            plugin = mujoco_ros_io.setup(model, data, None)
        plugin.publish_step(model, data)
        plugin.publish_step(model, data)
        assert bool(bridge.call_args.args[1]) == active
        assert joint_log.messages == discovery_warnings(active)


def test_joint_discovery_graph(peer, joint_log):
    from mujoco_ros_io import setup

    states = []
    peer.create_subscription(JointState, "/joint_states", states.append, 1)
    model = discovery_model(False)
    data = mujoco.MjData(model)
    plugin = setup(model, data, None)
    try:
        for generation, active in enumerate((False, True, False)):
            if generation:
                model = discovery_model(active)
                data = mujoco.MjData(model)
                data.qpos[0] = generation
                plugin.publish_step(model, data)
            assert joint_log.messages == discovery_warnings(active)
            wait_for(peer, lambda: states and states[-1].position[0] == generation,
                     lambda: plugin.publish_step(model, data))
            assert states[-1].name == ["idle", "joint_1", "drive", "other"]
            wait_for(peer, lambda: peer.count_subscribers("/joint_command") == int(active),
                     lambda: None)
            assert joint_log.messages == discovery_warnings(active)
            joint_log.clear()
    finally:
        plugin.close()


def test_close_releases_graph_and_reload_replaces_node(peer):
    from mujoco_ros_io import setup

    model = mujoco.MjModel.from_xml_string("<mujoco/>")
    data = mujoco.MjData(model)
    plugin = setup(model, data, None)
    native = plugin._bridge

    def ready(count):
        return (peer.get_node_names().count("mujoco_ros_io") == count
                and peer.count_publishers("/clock") == count)

    try:
        wait_for(peer, lambda: ready(1), lambda: None)
        assert peer.count_subscribers("/joint_command") == 0
        replacement = mujoco.MjModel.from_xml_string("<mujoco/>")
        plugin.publish_step(replacement, mujoco.MjData(replacement))
        wait_for(peer, lambda: ready(1), lambda: None)
        plugin.close()
        plugin.close()
        wait_for(peer, lambda: ready(0), lambda: None)
    finally:
        native.close()
        plugin.close()


@pytest.mark.parametrize(("configured", "effective"), [
    ({}, ("LOCALHOST", "73")),
    ({"ROS_AUTOMATIC_DISCOVERY_RANGE": "", "ROS_DOMAIN_ID": ""}, ("LOCALHOST", "73")),
    ({"ROS_AUTOMATIC_DISCOVERY_RANGE": "SUBNET"}, ("LOCALHOST", "73")),
    ({"MJ_ROS_DISCOVERY_RANGE": "SUBNET", "ROS_DOMAIN_ID": "0"}, ("SUBNET", "0")),
    ({"ROS_AUTOMATIC_DISCOVERY_RANGE": "SUBNET", "MJ_ROS_DISCOVERY_RANGE": ""},
     ("LOCALHOST", "73")),
    ({"ROS_DOMAIN_ID": "0"}, ("LOCALHOST", "0")),
    ({"ROS_AUTOMATIC_DISCOVERY_RANGE": "OFF", "ROS_DOMAIN_ID": "31"}, ("OFF", "31")),
])
def test_ros_environment_defaults_and_explicit_values(configured, effective):
    from mujoco_ros_io import _configure_ros_environment

    env = dict(configured)
    assert _configure_ros_environment(env) == effective
    assert (env["ROS_AUTOMATIC_DISCOVERY_RANGE"], env["ROS_DOMAIN_ID"]) == effective


def test_ros_environment_after_jazzy_setup():
    env = os.environ.copy()
    for name in ("ROS_AUTOMATIC_DISCOVERY_RANGE", "ROS_DOMAIN_ID", "MJ_ROS_DISCOVERY_RANGE"):
        env.pop(name, None)
    subprocess.run(
        ["bash", "-ec", 'source /opt/ros/jazzy/setup.bash; exec "$@"', "bash",
         sys.executable, "-c", """
import os
from mujoco_ros_io import _configure_ros_environment

assert os.environ["ROS_AUTOMATIC_DISCOVERY_RANGE"] == "SUBNET"
assert _configure_ros_environment(os.environ) == ("LOCALHOST", "73")
"""], env=env, check=True,
    )


@pytest.mark.parametrize(("orthographic", "expected"), [(False, 90.0), (True, None)])
def test_camera_fov_with_legacy_projection_flag(orthographic, expected):
    from mujoco_ros_io import _Plugin

    model = mujoco.MjModel.from_xml_string("""
        <mujoco><worldbody><camera name="camera" fovy="90"/></worldbody></mujoco>
    """)
    plugin = _Plugin.__new__(_Plugin)
    plugin._model = SimpleNamespace(
        camera=model.camera, cam_sensorsize=model.cam_sensorsize,
        cam_orthographic=[orthographic],
    )
    assert plugin._camera_fov("camera") == expected


@pytest.mark.parametrize("publish_clock", [True, False])
def test_core_topics(peer, publish_clock):
    from mujoco_ros_io import setup

    model = discovery_model(True)
    data = mujoco.MjData(model)
    options = dict(clock_topic="arm/time", joint_states_topic="/arm/state",
                   joint_command_topic="arm/cmd", publish_clock=publish_clock,
                   publish_every_n_steps=2, queue_size=4)
    states, clocks = [], []
    state = peer.create_subscription(JointState, "/arm/state", states.append, 4)
    clock = peer.create_subscription(Clock, "/arm/time", clocks.append, 4)
    command = peer.create_publisher(JointState, "/arm/cmd", 4)
    with ExitStack() as cleanup:
        plugin = setup(model, data, {"core_io": options})
        cleanup.callback(plugin.close)
        wait_for(peer, lambda: state.get_publisher_count() or peer.count_publishers("/joint_states"),
                 lambda: None)
        assert state.get_publisher_count() == 1
        wait_for(peer, lambda: command.get_subscription_count() == 1
                 and clock.get_publisher_count() == int(publish_clock), lambda: None)

        def warmup():
            plugin.publish_step(model, data)
            plugin.publish_step(model, data)

        wait_for(peer, lambda: states and (not publish_clock or clocks), warmup)
        assert peer.count_publishers("/clock") == 0
        for second in range(1, 5):
            data.time = second
            plugin.publish_step(model, data)
        wait_for(peer, lambda: states[-1].header.stamp.sec == 4
                 and (not publish_clock or clocks[-1].clock.sec == 4), lambda: None)
        assert [msg.header.stamp.sec for msg in states if msg.header.stamp.sec] == [2, 4]
        assert [msg.clock.sec for msg in clocks if msg.clock.sec] == ([2, 4] if publish_clock else [])


@pytest.mark.parametrize(("key", "topic"), [
    ("joint_states_topic", "cmd_vel"),
    ("joint_command_topic", "/cmd_vel"),
    ("clock_topic", "/cmd_vel"),
])
def test_chassis_topic_collision(warehouse_model, key, topic):
    from mujoco_ros_io import setup

    with pytest.raises(SystemExit, match="/" + key.removesuffix("_topic")):
        setup(warehouse_model, mujoco.MjData(warehouse_model), {"core_io": {key: topic}}).close()


@pytest.mark.parametrize("mode", ["stream", "headless"])
def test_commands_and_state_each_step(monkeypatch, tmp_path, mode):
    import mjviz
    import mjviz.__main__
    import mujoco_ros_io

    entry = tmp_path / "step.xml"
    entry.write_text("""
        <mujoco>
          <option timestep=".0078125"/>
          <worldbody><body><joint name="j"/><geom size=".1"/></body></worldbody>
          <actuator><motor joint="j"/></actuator>
        </mujoco>
    """)
    monkeypatch.setenv("MJ_MODEL", str(entry))
    monkeypatch.setenv("MJ_WS_RATE_HZ", "1")
    monkeypatch.setenv("MJ_IO_PLUGIN", "mujoco_ros_io:setup")
    bridge = Mock()
    bridge.commands.side_effect = lambda now, track: ([(0, 1 + now)], None)
    monkeypatch.setattr(mujoco_ros_io, "Bridge", lambda *args: bridge)
    observed = []
    states = []
    step = mujoco.mj_step

    def record(model, data):
        observed.append(data.ctrl[0])
        step(model, data)
        states.append((data.time, ["j"], data.qpos.tolist(), data.qvel.tolist(),
                       data.qfrc_actuator.tolist()))

    monkeypatch.setattr(mujoco, "mj_step", record)
    if mode == "stream":
        sim = mjviz.Simulation(mjviz.Config.from_env())

        async def run():
            loop = asyncio.get_running_loop()
            now = 0.0

            async def stall(delay):
                nonlocal now
                now += 5.5 / 128

            with monkeypatch.context() as clock:
                clock.setattr(loop, "time", lambda: now)
                clock.setattr(asyncio, "sleep", stall)
                await sim.run(lambda: sim.physics_step >= 6)

        with sim.open_io():
            asyncio.run(run())
            assert sim.physics_step == 6
            sim.publish_io()
    else:
        monkeypatch.setattr(sys, "argv", ["mj-up", "headless", "--steps", "6"])
        mjviz.__main__.main()
    assert observed == [1 + i / 128 for i in range(6)]
    assert bridge.commands.call_count == 6
    assert [call.args[0] for call in bridge.publish_state.call_args_list] == [
        i / 128 for i in range(1, 7)
    ]
    assert [call.args for call in bridge.publish_state.call_args_list] == states


def test_reload_replaces_step_publisher(monkeypatch, tmp_path):
    import mjviz
    import mujoco_ros_io

    entry = tmp_path / "reload.xml"
    entry.write_text("<mujoco/>")
    monkeypatch.setenv("MJ_MODEL", str(entry))
    monkeypatch.setenv("MJ_IO_PLUGIN", "mujoco_ros_io:setup")
    old, new = Mock(), Mock()
    for bridge in (old, new):
        bridge.commands.return_value = ([], None)
    monkeypatch.setattr(mujoco_ros_io, "Bridge", Mock(side_effect=[old, new]))
    sim = mjviz.Simulation(mjviz.Config.from_env())
    with sim.open_io():
        sim.advance()
        sim.reload()
        old.close.assert_called_once()
        sim.advance()
        sim.advance()
        assert old.publish_state.call_count == 1
        assert new.publish_state.call_count == 2
    assert sim.publish_step is None
    new.close.assert_called_once()


def test_frame_after_reset_does_not_publish_state(monkeypatch, tmp_path):
    import mjviz
    import mujoco_ros_io

    entry = tmp_path / "reset.xml"
    entry.write_text("<mujoco/>")
    monkeypatch.setenv("MJ_MODEL", str(entry))
    monkeypatch.setenv("MJ_IO_PLUGIN", "mujoco_ros_io:setup")
    bridge = Mock()
    bridge.commands.return_value = ([], None)
    monkeypatch.setattr(mujoco_ros_io, "Bridge", lambda *args: bridge)
    sim = mjviz.Simulation(mjviz.Config.from_env())
    with sim.open_io():
        sim.advance()
        mujoco.mj_resetData(sim.model, sim.data)
        sim.publish_io()
        sim.data.time = 10.0
        sim.publish_io()
        assert bridge.publish_state.call_count == 1
        sim.advance()
        assert bridge.publish_state.call_count == 2
        assert bridge.publish_state.call_args.args[0] == sim.data.time


def test_frame_only_host_is_rejected(warehouse_model):
    from mujoco_ros_io import setup

    data = mujoco.MjData(warehouse_model)
    plugin = setup(warehouse_model, data, None)
    try:
        mujoco.mj_step(warehouse_model, data)
        with pytest.raises(RuntimeError, match="publish_step"):
            plugin.publish(warehouse_model, data)
    finally:
        plugin.close()


@pytest.mark.parametrize("configured", [False, True])
def test_wheel_priority_and_invalid_values(monkeypatch, peer, warehouse_model, capfd, configured):
    from mj_devkit.scene import Chassis

    monkeypatch.setenv("MJ_IO_PLUGIN", "mujoco_ros_io:setup")
    model = warehouse_model
    model.actuator_gear[:, 0] = [2, -2]
    data = mujoco.MjData(model)
    chassis = Chassis("robot_left_wheel_drive", "robot_right_wheel_drive", 0.08, 0.4)
    sim = SimpleNamespace(model=model, data=data,
                          config=SimpleNamespace(chassis=chassis if configured else None))
    velocity = peer.create_publisher(Twist, "/cmd_vel", 1)
    joints = peer.create_publisher(JointState, "/joint_command", 1)
    with ExitStack() as cleanup:
        attach_io(sim, cleanup.callback)
        assert callable(sim.apply_io_commands)
        wait_for(peer, lambda: velocity.get_subscription_count() == joints.get_subscription_count() == 1,
                 lambda: None)
        twist = Twist()
        twist.linear.x = 0.4
        twist.angular.z = 0.4
        velocity.publish(twist)
        wait_for(peer, lambda: np.allclose(data.ctrl, [4.0, 6.0]), sim.apply_io_commands)
        velocity.publish(twist)
        joints.publish(JointState(name=["left", "right"], velocity=[3.0, float("nan")]))
        for publisher in (velocity, joints):
            assert publisher.wait_for_all_acked(Duration(seconds=2))
        warnings = []
        wait_for(peer, lambda: "missing or non-finite value" in "".join(warnings),
                 lambda: warnings.append(capfd.readouterr().err))
        sim.apply_io_commands()
        assert data.ctrl == pytest.approx([3.0, 6.0])
        sim.publish_step(model, data)
        assert data.ctrl == pytest.approx([3.0, 6.0])
        sim.apply_io_commands()
        assert data.ctrl == pytest.approx([4.0, 6.0])


def test_invalid_twist_warns_without_refreshing_timeout(monkeypatch, peer, warehouse_model, capfd):
    monkeypatch.setenv("MJ_IO_PLUGIN", "mujoco_ros_io:setup")
    data = mujoco.MjData(warehouse_model)
    sim = SimpleNamespace(model=warehouse_model, data=data, config=SimpleNamespace(chassis=None))
    velocity = peer.create_publisher(Twist, "/cmd_vel", 1)
    with ExitStack() as cleanup:
        attach_io(sim, cleanup.callback)
        wait_for(peer, lambda: velocity.get_subscription_count() == 1, lambda: None)
        twist = Twist()
        twist.linear.x = 0.4
        twist.angular.z = 0.4
        velocity.publish(twist)
        assert velocity.wait_for_all_acked(Duration(seconds=2))
        wait_for(peer, lambda: np.allclose(data.ctrl, [4.0, 6.0]), sim.apply_io_commands)
        twist.linear.x = float("inf")
        velocity.publish(twist)
        assert velocity.wait_for_all_acked(Duration(seconds=2))
        warnings = []
        wait_for(peer, lambda: "non-finite /cmd_vel" in "".join(warnings),
                 lambda: warnings.append(capfd.readouterr().err))
        data.time = 0.49
        sim.apply_io_commands()
        assert data.ctrl == pytest.approx([4.0, 6.0])
        data.time = 0.5
        sim.apply_io_commands()
        assert data.ctrl == pytest.approx([0.0, 0.0])


def test_one_write_per_wheel(monkeypatch, warehouse_model):
    import mujoco_ros_io

    monkeypatch.setenv("MJ_IO_PLUGIN", "mujoco_ros_io:setup")
    bridge = Mock()
    bridge.commands.return_value = ([(0, 3.0)], (4.0, 6.0))
    monkeypatch.setattr(mujoco_ros_io, "Bridge", lambda *args: bridge)
    writes = []

    class Controls:
        def __setitem__(self, index, value):
            writes.append((index, value))

    data = SimpleNamespace(time=0.0, ctrl=Controls())
    sim = SimpleNamespace(model=warehouse_model, data=data, config=SimpleNamespace(chassis=None))
    with ExitStack() as cleanup:
        attach_io(sim, cleanup.callback)
        assert callable(sim.apply_io_commands)
        sim.apply_io_commands()
        assert sorted(writes) == [(0, 3.0), (1, 6.0)]


@pytest.mark.parametrize(("args", "image", "info"), [
    ("-r __ns:=/robot1", "/robot1/front_color/image_raw", "/robot1/front_color/camera_info"),
    ("-r /front_color/image_raw:=/video", "/video", "/front_color/camera_info"),
    ("-p topics.front_color:=/cam/pixels", "/cam/pixels", "/cam/camera_info"),
    ("-r __ns:=/bot -p topics.front_color:=/cam/raw -r /cam/raw:=/feed", "/feed", "/cam/camera_info"),
])
def test_sensor_args(monkeypatch, peer, args, image, info):
    from mujoco_ros_io import setup

    monkeypatch.setenv("MJ_ROS_ARGS", "--ros-args " + args)
    model = mujoco.MjModel.from_xml_string('<mujoco><worldbody><camera name="front"/></worldbody></mujoco>')
    hub = OutputHub((
        ("front", "rgb", lambda: np.zeros((2, 3, 3), dtype=np.uint8)),
        ("front", "depth", lambda: np.ones((2, 3), dtype=np.float32)),
    ), lambda: None)
    images, infos, depths = [], [], []
    prefix = "/robot1" if "__ns:=/robot1" in args else "/bot" if "__ns:=/bot" in args else ""
    peer.create_subscription(Image, image, images.append, 1)
    peer.create_subscription(CameraInfo, info, infos.append, 1)
    peer.create_subscription(Image, prefix + "/front_depth/image_raw", depths.append, 1)
    plugin = setup(model, mujoco.MjData(model), None)
    try:
        plugin.register_output(hub)
        wait_for(peer, lambda: images and infos and depths, lambda: hub.step(1.0))
        assert images[0].header.frame_id == infos[0].header.frame_id == "front_color"
        assert depths[0].header.frame_id == "front_depth"
        assert (images[0].encoding, depths[0].encoding) == ("rgb8", "32FC1")
        assert peer.count_publishers("/clock") == peer.count_publishers("/joint_states") == 1
    finally:
        plugin.close()


@pytest.mark.parametrize(("sources", "args", "error"), [
    ([("bad-name", "rgb")], "", "invalid sensor frame.*bad-name"),
    ([("2bad", "imu")], "", "invalid sensor frame.*2bad"),
    ([("eye", "rgb"), ("eye_color", "imu")], "", "duplicate sensor frame eye_color"),
    ([("base", "lidar_2d"), ("base", "lidar_2d")], "", "duplicate sensor frame base"),
    ([("a", "imu"), ("b", "imu")], "-r b/data:=a/data", "a.*Imu.*b.*Imu"),
    ([("a", "rgb"), ("b", "depth")], "-p topics.b_depth:=/a_color/other", "camera_info.*a_color.*CameraInfo.*b_depth.*CameraInfo"),
    ([("a", "imu")], "-r a/data:=/clock", "clock.*Imu"),
    ([("a", "imu")], "-p topics.a:=/cmd_vel", "cmd_vel.*Imu"),
    ([("a", "imu")], "-p topics.missing:=/test", "unknown sensor.*missing"),
    ([("a", "imu")], "-p topics.a:=relative", "invalid MJ_ROS_ARGS assignment -p topics.a:=relative"),
])
def test_invalid_sensors(monkeypatch, sources, args, error):
    from mujoco_ros_io import setup

    monkeypatch.setenv("MJ_ROS_ARGS", "--ros-args " + args)
    model = mujoco.MjModel.from_xml_string("<mujoco/>")
    hub = Mock(sources=[(name, kind, None) for name, kind in sources])
    with ExitStack() as cleanup, pytest.raises(SystemExit, match=error):
        plugin = setup(model, mujoco.MjData(model), None)
        cleanup.callback(plugin.close)
        plugin.register_output(hub)
    hub.register.assert_not_called()


def shared_names(text):
    return re.sub(r"\b(color|depth|lidar|imu)\b", lambda match: SHARED_NAMES[match[0]], text)


SHARED_ERRORS = {
    "-r imu/data:=/tf": "topic collision at /tf between /tf and imu (Imu)",
    "-p topics.depth:=/color/image_raw": "topic collision at /color/image_raw between color (Image) and depth (Image)",
    "-r /cmd_vel:=/clock": "topic collision at /clock between /clock and /cmd_vel",
    "-p topics.lidar:=/x": "use topics.lidar.scan or topics.lidar.points for LiDAR lidar",
    "-p topics.imu.scan:=/x": "unknown sensor overrides ['imu.scan']",
    "-p topics.color:=relative": "invalid MJ_ROS_ARGS assignment -p topics.color:=relative",
    "-p topics.nosuch:=/x": "unknown sensor overrides ['nosuch']",
}


SHARED_TOPICS = "/color/image_raw /color/camera_info /depth/image_raw /depth/camera_info /lidar/scan /lidar/points /imu/data"


@pytest.mark.parametrize(("args", "expected"), [
    ("", SHARED_TOPICS),
    ("-r __node:=x", "starts, node name `x`"),
    ("-r __name:=x", "starts, node name `x`"),
    ("-r /cmd_vel:=/robot1/cmd_vel", "starts, velocity commands on `/robot1/cmd_vel`"),
    ("-r /joint_command:=/robot1/joint_command", "starts, joint commands on `/robot1/joint_command`"),
    ("-r /clock:=/sim/clock -r /joint_states:=/r1/joint_states -r /tf:=/r1/tf -r /tf_static:=/r1/tf_static",
     "starts, all four moved, `/r1/tf_static` still transient_local"),
    ("-r __ns:=/bot", "sensor topics under `/bot`, core topics unchanged"),
    ("-r imu/data:=/tf", "fails, message names `imu` and `/tf`"),
    ("-p topics.depth:=/color/image_raw", "fails, message names `depth` and `color`"),
    ("-r /cmd_vel:=/clock", "fails, message names `/cmd_vel` and `/clock`"),
    ("-p topics.lidar:=/x", "fails, message suggests `topics.lidar.scan` and `topics.lidar.points`"),
    ("-p topics.lidar.scan:=/s -p topics.lidar.points:=/p", "`/s` and `/p`"),
    ("-p topics.color:=/cam/raw", "`/cam/raw` and `/cam/camera_info`"),
    ("-p topics.imu.scan:=/x", "fails (sub-keys are LiDAR only)"),
    ("-p topics.color:=relative", "fails"),
    ("-p topics.nosuch:=/x", "fails"),
    ("-p topics.color:=/a/raw -p topics.color:=/b/raw", "`/b/raw` and `/b/camera_info`, last value wins"),
], ids=[str(i) for i in range(1, 18)])
def test_shared_ros_args(monkeypatch, peer, args, expected):
    from mujoco_ros_io import setup

    monkeypatch.setenv("MJ_ROS_ARGS", "--ros-args " + shared_names(args) if args else "")
    model = chassis_model("""
        <camera name="cam"/>
        <body name="lidar"><site name="beam"/><site name="imu"/></body>
    """, """
        <sensor>
          <rangefinder site="beam"/>
          <accelerometer site="imu"/><gyro site="imu"/><framequat objtype="site" objname="imu"/>
        </sensor>
    """)
    data = mujoco.MjData(model)
    hub = setup_output(model=model, data=data, cameras=["cam"])
    names = re.findall(r"`([^`]+)`", shared_names(expected))
    with ExitStack() as cleanup:
        cleanup.callback(hub.close)

        def start():
            plugin = setup(model, data, None)
            cleanup.callback(plugin.close)
            plugin.register_output(hub)
            return plugin

        if expected.startswith("fails"):
            with pytest.raises(SystemExit) as error:
                start()
            assert str(error.value) == "ros_io error: " + shared_names(SHARED_ERRORS[args])
            for name in names:
                assert name in str(error.value)
            return
        plugin = start()
        if "node name" in expected:
            wait_for(peer, lambda: names[0] in peer.get_node_names(), lambda: None)
        elif "commands on" in expected:
            if "velocity" in expected:
                message = Twist()
                message.linear.x = 0.4
            else:
                message = JointState(name=["left"], velocity=[5.0])
            publisher = peer.create_publisher(type(message), names[0], 1)

            def step():
                publisher.publish(message)
                plugin.get_joint_commands()

            wait_for(peer, lambda: data.ctrl[0] == 5.0, step)
        elif "all four" in expected:
            clocks, states = [], []
            peer.create_subscription(Clock, "/sim/clock", clocks.append, 1)
            peer.create_subscription(JointState, "/r1/joint_states", states.append, 1)
            publish_step = plugin.publish_step
            data.time = 1.0
            wait_for(peer, lambda: clocks and states, lambda: publish_step(model, data))
            assert clocks[0].clock == states[0].header.stamp
            assert clocks[0].clock.sec == 1
            assert all(peer.count_publishers(topic) == 0 for topic in ("/clock", "/joint_states", "/r1/tf", "/r1/tf_static"))
        else:
            if expected == SHARED_TOPICS:
                names = shared_names(expected).split()
            elif "core topics unchanged" in expected:
                names = [names[0] + topic for topic in shared_names(SHARED_TOPICS).split()]
                names.extend(["/clock", "/joint_states"])
                wait_for(peer, lambda: peer.count_subscribers("/cmd_vel") == peer.count_subscribers("/joint_command") == 1,
                         lambda: None)
            wait_for(peer, lambda: all(peer.count_publishers(name) == 1 for name in names), lambda: None)


@pytest.mark.parametrize(("args", "sources", "message"), [
    ("--ros-args '", [], "invalid MJ_ROS_ARGS: No closing quotation"),
    ("-r a:=b", [], "MJ_ROS_ARGS expects --ros-args followed by -r or -p assignments"),
    ("--ros-args -r __ns:=bad -p topics.imu:=bad", [], "invalid MJ_ROS_ARGS assignment -r __ns:=bad"),
    ("--ros-args -x a:=b", [], "invalid MJ_ROS_ARGS assignment -x a:=b"),
    ("--ros-args -r /cmd_vel:=/clock", [], "topic collision at /clock between /clock and /cmd_vel"),
    ("--ros-args -p topics.lidar:=/x", [("lidar", "lidar_2d")],
     "use topics.lidar.scan or topics.lidar.points for LiDAR lidar"),
    ("--ros-args -p topics.z:=/x -p topics.imu.scan:=/y", [("imu", "imu")],
     "unknown sensor overrides ['imu.scan', 'z']"),
    ("", [("bad-name", "imu")], "invalid sensor frame 'bad-name'"),
    ("", [("imu", "imu"), ("imu", "imu")], "duplicate sensor frame imu"),
    ("--ros-args -p 'topics.a:=中\n\t\r\\\x01\x7f\x85\x9f\u2028\u2029'",
     [], r"invalid MJ_ROS_ARGS assignment -p topics.a:=中\n\t\r\\\x01\x7f\x85\x9f\u2028\u2029"),
    ("--ros-args -p 'topics.a\\b\n\x85:=/x'", [], r"unknown sensor overrides ['a\\b\n\x85']"),
    ("--ros-args -r lidar/points:=lidar/scan", [("lidar", "lidar_2d"), ("lidar", "lidar_3d")],
     "topic collision at /lidar/scan between lidar.scan (LaserScan) and lidar.points (PointCloud2)"),
])
def test_ros_args_stderr(args, sources, message):
    script = f"""
import mujoco
from types import SimpleNamespace
from mujoco_ros_io import setup

model = mujoco.MjModel.from_xml_string("<mujoco/>")
plugin = setup(model, mujoco.MjData(model), None)
plugin.register_output(SimpleNamespace(sources={[(name, kind, None) for name, kind in sources]!r}))
"""
    result = subprocess.run([sys.executable, "-c", script], env={**os.environ, "MJ_ROS_ARGS": args},
                            capture_output=True, text=True)
    assert result.returncode == 1
    assert result.stderr == f"ros_io error: {message}\n"


def test_discovery_info_on_stdout():
    result = subprocess.run([sys.executable, "-c", """
import mujoco
from mujoco_ros_io import setup

model = mujoco.MjModel.from_xml_string("<mujoco/>")
setup(model, mujoco.MjData(model), None).close()
"""], env={**os.environ, "MJ_ROS_ARGS": "", "ROS_DOMAIN_ID": "73"}, capture_output=True, text=True, check=True)
    assert "ROS_AUTOMATIC_DISCOVERY_RANGE=" in result.stdout
    assert "ROS_DOMAIN_ID=73" in result.stdout
