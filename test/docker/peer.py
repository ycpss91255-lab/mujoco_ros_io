import os
import socket
import sys
import time

import rclpy
from geometry_msgs.msg import Twist
from rclpy.qos import qos_profile_sensor_data
from rosgraph_msgs.msg import Clock
from sensor_msgs.msg import Imu

if os.environ.get("PEER_RETURN_ADDRESS"):
    reserved = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    reserved.bind(("", 25660))

rclpy.init(args=[])
node = rclpy.create_node("static_peer_probe")
if os.environ.get("FASTRTPS_DEFAULT_PROFILES_FILE"):
    shm = [name for name in os.listdir("/dev/shm") if "fastrtps" in name]
    assert not shm, shm
seen = set()
node.create_subscription(Clock, "/clock", lambda _: seen.add("clock"), 1)
node.create_subscription(Imu, "/imu/data", lambda msg: seen.add(msg.header.frame_id), qos_profile_sensor_data)
publisher = node.create_publisher(Twist, "/cmd_vel", 1)
command = Twist()
command.linear.x = int(sys.argv[1]) * .008
deadline = time.monotonic() + 4
matched = None
while time.monotonic() < deadline:
    publisher.publish(command)
    rclpy.spin_once(node, timeout_sec=.05)
    if len(seen) == 2 and publisher.get_subscription_count():
        matched = matched or time.monotonic()
        if time.monotonic() - matched > .5:
            break
node.destroy_node()
rclpy.shutdown()
print("received", int("clock" in seen), int("imu" in seen))
