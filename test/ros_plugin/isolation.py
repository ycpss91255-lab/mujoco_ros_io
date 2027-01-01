import os
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace

from geometry_msgs.msg import Twist
from rosgraph_msgs.msg import Clock
from sensor_msgs.msg import JointState


def simulate(state):
    import mujoco
    from mj_devkit.io import attach_io

    assert not os.environ.get("ROS_DOMAIN_ID")
    assert os.environ["ROS_AUTOMATIC_DISCOVERY_RANGE"] == "SUBNET"
    assert not os.environ.get("MJ_ROS_DISCOVERY_RANGE")
    os.environ["MJ_IO_PLUGIN"] = "mujoco_ros_io:setup"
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
    sim = SimpleNamespace(model=model, data=data, config=SimpleNamespace(chassis=None))
    with ExitStack() as cleanup:
        attach_io(sim, cleanup.callback)
        assert os.environ["ROS_DOMAIN_ID"] == "73"
        (state / "ready").touch()
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if (state / "abort").exists():
                return
            sim.apply_io_commands()
            data.time += 0.02
            sim.publisher.publish(model, data)
            if abs(data.ctrl[0] - 8.0) < 1e-8 and abs(data.ctrl[1] - 8.0) < 1e-8:
                (state / "applied").touch()
                if (state / "matched").exists():
                    print("Matched peer reached both wheel controls at 8 rad/s", flush=True)
                    return
            else:
                assert list(data.ctrl) == [0.0, 0.0], data.ctrl
            time.sleep(0.02)
        raise AssertionError("Matched peer command never reached the simulation")


def probe(state, isolated):
    import rclpy

    deadline = time.monotonic() + 15
    while state is not None and not (state / "ready").exists():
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
        print(f"SUBNET domain {node.context.get_domain_id()} found no plugin endpoints "
              "and received no samples", flush=True)
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "remote":
        assert os.environ["ROS_DOMAIN_ID"] == "73"
        assert os.environ["ROS_AUTOMATIC_DISCOVERY_RANGE"] == "SUBNET"
        probe(None, isolated=True)
    elif mode == "simulate":
        simulate(Path(sys.argv[2]))
    else:
        assert mode in ("isolated", "matched")
        probe(Path(sys.argv[2]), mode == "isolated")
