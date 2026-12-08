import csv
import json
import sys
import time
from pathlib import Path

import rclpy
from geometry_msgs.msg import Twist
from sensor_msgs.msg import JointState


def drive(node, output):
    def send(topic, message, count):
        publisher = node.create_publisher(type(message), topic, 1)
        deadline = time.monotonic() + 10
        while publisher.get_subscription_count() < 1:
            assert time.monotonic() < deadline, f"No subscriber for {topic}"
            rclpy.spin_once(node, timeout_sec=0.1)
        for _ in range(count):
            publisher.publish(message)
            sent = time.time_ns()
            time.sleep(0.05)
        node.destroy_publisher(publisher)
        return sent

    send("/joint_command", JointState(
        name=["integration_position", "integration_velocity", "integration_motor"],
        position=[0.1] * 3, velocity=[0.2] * 3, effort=[0.3] * 3), 10)
    twist = Twist()
    twist.linear.x = 0.8
    last = send("/cmd_vel", twist, 150)
    (output / "last_command_ns").write_text(str(last))


def video(node, output):
    publisher = node.create_publisher(Twist, "/cmd_vel", 1)
    deadline = time.monotonic() + 15
    while publisher.get_subscription_count() < 1:
        assert time.monotonic() < deadline, "No subscriber for /cmd_vel"
        rclpy.spin_once(node, timeout_sec=0.1)
    deadline = time.monotonic() + 90
    ready = output / "camera-ready"
    while not ready.exists():
        assert time.monotonic() < deadline, "Viewer did not start frame capture"
        time.sleep(0.05)
    start = time.monotonic() + 1
    time.sleep(1)
    for step in range(87):
        command = Twist()
        command.linear.x = 0.8 if step < 43 else -0.8
        publisher.publish(command)
        time.sleep(max(0, start + (step + 1) / 10 - time.monotonic()))


def verify(output):
    with (output / "controls.csv").open() as stream:
        rows = [{key: float(value) for key, value in row.items()}
                for row in csv.DictReader(stream)]
    last = int((output / "last_command_ns").read_text())
    active = [row for row in rows if row["left_ctrl"] or row["right_ctrl"]]
    assert active, "No wheel controls changed"
    assert all(not row["left_ctrl"] and not row["right_ctrl"]
               for row in rows if row["wall_ns"] <= int((output / "isolated_until_ns").read_text())), (
        "A wheel control changed during the isolated probes")
    for field, expected in (("position_ctrl", .1), ("velocity_ctrl", .2), ("effort_ctrl", .3),
                            ("left_ctrl", 10), ("right_ctrl", 10)):
        assert any(abs(row[field] - expected) < 1e-8 for row in rows), (field, expected)
    stopped = next(row for row in rows if row["wall_ns"] > active[-1]["wall_ns"])
    at_last = next(row for row in rows if row["wall_ns"] >= last)
    timeout = stopped["sim_s"] - at_last["sim_s"]
    assert .45 <= timeout <= .60, f"Wheel timeout was {timeout:.3f} simulation seconds"
    peaks = {key: max(abs(row[key]) for row in active) for key in ("left_rad_s", "right_rad_s")}
    assert min(peaks.values()) > 1, peaks
    assert max(abs(rows[-1][key]) for key in peaks) < .5, rows[-1]
    push = max(row["pallet_x"] for row in active) - active[0]["pallet_x"]
    assert push > .02, f"Pallet moved only {push:.3f} m"
    report = {"wheel_peak_rad_s": peaks, "wheel_final_rad_s": {key: rows[-1][key] for key in peaks},
              "pallet_displacement_m": push, "timeout_sim_s": timeout,
              "wheel_control_after_timeout": [stopped["left_ctrl"], stopped["right_ctrl"]],
              "position_velocity_effort_ctrl": [.1, .2, .3]}
    (output / "commands.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    mode, path = sys.argv[1:]
    if mode == "verify":
        verify(Path(path))
    else:
        assert mode in ("drive", "video")
        rclpy.init(args=[])
        node = rclpy.create_node("mujoco_integration_driver")
        try:
            if mode == "video":
                video(node, Path(path))
            else:
                drive(node, Path(path))
        finally:
            node.destroy_node()
            rclpy.shutdown()
