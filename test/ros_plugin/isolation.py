import os
import sys
import time
from pathlib import Path

from geometry_msgs.msg import Twist
from rosgraph_msgs.msg import Clock
from sensor_msgs.msg import JointState


def simulate(state):
    import mujoco
    from mujoco_ros_io import setup

    assert "ROS_DOMAIN_ID" not in os.environ
    assert "ROS_AUTOMATIC_DISCOVERY_RANGE" not in os.environ
    model = mujoco.MjModel.from_xml_string("""
      <mujoco>
        <worldbody>
          <camera name="camera"/>
          <body><joint name="left"/><geom size=".1"/></body>
          <body><joint name="right"/><geom size=".1"/></body>
        </worldbody>
        <actuator>
          <velocity name="left_wheel_drive" joint="left" ctrlrange="-20 20"/>
          <velocity name="right_wheel_drive" joint="right" ctrlrange="-20 20"/>
        </actuator>
      </mujoco>
    """)
    data = mujoco.MjData(model)
    plugin = setup(model, data, None)
    try:
        (state / "ready").touch()
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if (state / "abort").exists():
                return
            data.time += 0.02
            plugin.publish(model, data)
            if abs(data.ctrl[0] - 8.0) < 1e-8 and abs(data.ctrl[1] - 8.0) < 1e-8:
                (state / "applied").touch()
                if (state / "matched").exists():
                    print("Matched peer reached both wheel controls at 8 rad/s", flush=True)
                    return
            else:
                assert list(data.ctrl) == [0.0, 0.0], data.ctrl
            time.sleep(0.02)
        raise AssertionError("Matched peer command never reached the simulation")
    finally:
        plugin.close()


def probe(state, isolated):
    import rclpy

    deadline = time.monotonic() + 15
    while not (state / "ready").exists():
        assert time.monotonic() < deadline, "Simulator startup timed out"
        time.sleep(0.05)
    rclpy.init(args=[])
    node = rclpy.create_node("mujoco_ros_io_isolation_probe")
    prefix = "/mujoco_ros_io_isolation_test"
    seen = set()
    node.create_subscription(Clock, f"{prefix}/clock", lambda _: seen.add("clock"), 1)
    node.create_subscription(JointState, f"{prefix}/joint_states", lambda _: seen.add("joints"), 1)
    command = node.create_publisher(Twist, f"{prefix}/cmd_vel", 1)
    twist = Twist()
    twist.linear.x = 0.32 if isolated else 0.64
    try:
        deadline = time.monotonic() + (5 if isolated else 15)
        while time.monotonic() < deadline:
            command.publish(twist)
            rclpy.spin_once(node, timeout_sec=0.05)
            if isolated:
                assert not any(name.startswith(prefix + "/") and any(
                    endpoint.node_name == "mujoco_ros_io"
                    for endpoint in (node.get_publishers_info_by_topic(name)
                                     + node.get_subscriptions_info_by_topic(name))
                ) for name, _ in node.get_topic_names_and_types())
                assert not seen and command.get_subscription_count() == 0
            elif seen == {"clock", "joints"} and (state / "applied").exists():
                (state / "matched").touch()
                print("LOCALHOST domain 73 received clock and joints and reached cmd_vel", flush=True)
                return
        assert isolated, f"Matched peer did not complete round trip: {seen}"
        print("SUBNET domain 0 found no plugin endpoints and received no samples", flush=True)
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    mode, directory = sys.argv[1:3]
    if mode == "simulate":
        simulate(Path(directory))
    else:
        assert mode in ("isolated", "matched")
        probe(Path(directory), mode == "isolated")
