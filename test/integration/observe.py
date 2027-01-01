import argparse
import csv
import json
import math
import statistics
import time
from pathlib import Path

import rclpy
from geometry_msgs.msg import Twist
from rclpy.qos import QoSProfile, ReliabilityPolicy
from rosgraph_msgs.msg import Clock
from sensor_msgs.msg import CameraInfo, Image, Imu, JointState, LaserScan, PointCloud2


STATE = {"/clock": Clock, "/joint_states": JointState}
SENSORS = {
    "/robot_camera_color/image_raw": Image,
    "/robot_camera_color/camera_info": CameraInfo,
    "/robot_camera_depth/image_raw": Image,
    "/robot_camera_depth/camera_info": CameraInfo,
    "/robot_chassis/scan": LaserScan,
    "/robot_chassis/points": PointCloud2,
    "/robot_imu/data": Imu,
}


def nanos(stamp):
    return stamp.sec * 1_000_000_000 + stamp.nanosec


def discover(node, topics, absent=()):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        visible = {name for name, _ in node.get_topic_names_and_types()}
        if topics.keys() <= visible and not absent:
            return
        assert not visible.intersection(absent), f"Unexpected topics: {visible.intersection(absent)}"
        rclpy.spin_once(node, timeout_sec=0.1)
    missing = topics.keys() - visible
    assert not missing, f"Missing ROS topics: {sorted(missing)}"


def summarize(values):
    ordered = sorted(values)
    return {
        "mean": statistics.mean(values),
        "p50": statistics.median(values),
        "p95": ordered[math.ceil(0.95 * len(ordered)) - 1],
        "max": ordered[-1],
    }


def measure(node, args):
    topics = STATE | SENSORS if args.mode == "hook" else STATE
    discover(node, topics, SENSORS if args.mode == "main" else ())
    config = json.loads((args.output / "config.json").read_text())
    samples = {name: [] for name in topics}
    qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE)
    start = time.monotonic()
    latest_clock = None

    def receive(name, message, info):
        nonlocal latest_clock
        received = time.time_ns()
        stamp = nanos(message.clock if name == "/clock" else message.header.stamp)
        if name == "/clock":
            latest_clock = stamp
        if name != "/clock" and not samples[name]:
            print(f"{name} frame_id={message.header.frame_id!r}")
        if isinstance(message, Imu):
            q = message.orientation
            orientation = (q.x, q.y, q.z, q.w)
            if not samples[name]:
                print(f"IMU {orientation=} orientation_covariance[0]={message.orientation_covariance[0]}")
            assert orientation == (0, 0, 0, 0), orientation
            assert message.orientation_covariance[0] == -1, message.orientation_covariance
        samples[name].append((time.monotonic() - start, info["source_timestamp"],
                              received, stamp, latest_clock))

    def callback(name):
        def record(message, info):
            receive(name, message, info)
        return record

    subscriptions = [node.create_subscription(kind, name, callback(name), qos)
                     for name, kind in topics.items()]
    while time.monotonic() < start + args.seconds + 2:
        rclpy.spin_once(node, timeout_sec=0.1)

    report = {}
    with (args.output / "samples.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["topic", "elapsed_s", "publish_ns", "receive_ns",
                         "stamp_ns", "latest_clock_ns", "receive_interval_hz",
                         "publish_interval_hz", "latency_ms"])
        for name, readings in samples.items():
            readings = [row for row in readings if row[0] >= 1]
            assert len(readings) > 1, f"{name}: no samples"
            span = readings[-1][0] - readings[0][0]
            assert span >= args.seconds, f"{name}: only {span:.3f} seconds sampled"
            rates, publish_rates, latencies, offsets = [], [], [], []
            previous = None
            previous_source = None
            for row in readings:
                elapsed, source, received, stamp, clock = row
                assert 0 < source <= received, f"{name}: invalid DDS source timestamp {row}"
                latency = (received - source) / 1e6
                rate = publish_rate = None
                if previous is not None:
                    rate = 1 / (elapsed - previous)
                    rates.append(rate)
                    assert source > previous_source, f"{name}: out-of-order DDS source stamps"
                    publish_rate = 1e9 / (source - previous_source)
                    publish_rates.append(publish_rate)
                previous = elapsed
                previous_source = source
                latencies.append(latency)
                if clock is not None:
                    offsets.append((stamp - clock) / 1e6)
                writer.writerow([name, *row, rate, publish_rate, latency])
            measured = (len(readings) - 1) / span
            report[name] = {
                "count": len(readings), "span_s": span, "configured_hz": config["state_hz" if name in STATE else "output_hub_hz"],
                "hz": {"mean": measured, "min": min(rates), "max": max(rates),
                       "std": statistics.pstdev(rates)},
                "publish_hz": {"mean": (len(readings) - 1) * 1e9 / (readings[-1][1] - readings[0][1]),
                               "min": min(publish_rates), "max": max(publish_rates),
                               "std": statistics.pstdev(publish_rates)},
                "latency_ms": summarize(latencies),
                "stamp_minus_latest_clock_ms": summarize(offsets),
            }
    (args.output / "rates.json").write_text(json.dumps(report, indent=2) + "\n")
    for name, row in report.items():
        minimum = row["configured_hz"] * args.minimum_fraction
        for field in ("hz", "publish_hz"):
            measured = row[field]["mean"]
            assert measured >= minimum, f"{name}: {field} {measured:.2f} Hz below {minimum:.2f} Hz"
    for subscription in subscriptions:
        node.destroy_subscription(subscription)


def probe(node, domain, drive):
    assert node.context.get_domain_id() == domain
    publisher = node.create_publisher(Twist, "/cmd_vel", 1)
    if drive:
        discover(node, STATE)
        print("Discovered", sorted(STATE))
    matched = False
    message = Twist()
    message.linear.x = 0.8
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if drive:
            matched |= publisher.get_subscription_count() > 0
        else:
            for topic in STATE | SENSORS:
                assert not node.get_publishers_info_by_topic(topic), f"Discovered {topic}"
            assert publisher.get_subscription_count() == 0, "Isolated /cmd_vel matched a subscriber"
        publisher.publish(message)
        rclpy.spin_once(node, timeout_sec=0.05)
    if drive:
        assert matched, "No /cmd_vel subscriber"
        print(f"Domain {domain} matched /cmd_vel")
        return
    print(f"Domain {domain} found no simulator publishers or /cmd_vel subscribers")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("hook", "main", "isolate", "drive"))
    parser.add_argument("--seconds", type=float, default=10)
    parser.add_argument("--minimum-fraction", type=float, default=0.9)
    parser.add_argument("--domain", type=int)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rclpy.init(args=[])
    node = rclpy.create_node("mujoco_integration_observer")
    try:
        if args.mode in ("isolate", "drive"):
            probe(node, args.domain, args.mode == "drive")
        else:
            measure(node, args)
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
