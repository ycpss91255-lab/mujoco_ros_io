import os
import socket
import time

import mujoco
from mj_devkit.output import OutputHub
from mujoco_ros_io import setup

model = mujoco.MjModel.from_xml_string("""
<mujoco>
  <worldbody>
    <camera name="camera"/>
    <body pos="0 .2 0"><joint name="left"/><geom size=".1"/></body>
    <body pos="0 -.2 0"><joint name="right"/><geom size=".1"/></body>
  </worldbody>
  <actuator>
    <velocity name="left_wheel_drive" joint="left" ctrlrange="-20 20"/>
    <velocity name="right_wheel_drive" joint="right" ctrlrange="-20 20"/>
  </actuator>
</mujoco>
""")
data = mujoco.MjData(model)
if os.environ.get("RESERVE_DISCOVERY_PORTS"):
    ports = [socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(6)]
    for index, port in enumerate(ports):
        port.bind(("", 7410 + 250 * int(os.environ["ROS_DOMAIN_ID"]) + 2 * index))
plugin = setup(model, data, None)
if os.environ.get("FASTRTPS_DEFAULT_PROFILES_FILE"):
    shm = [name for name in os.listdir("/dev/shm") if "fastrtps" in name]
    assert not shm, shm
imu = dict(orientation=[1., 0., 0., 0.], ang_vel=[0., 0., 0.], lin_acc=[0., 0., 9.81])
hub = OutputHub((("imu", "imu", lambda: imu),), lambda: None)
plugin.register_output(hub)
moved = set()
print("ready", flush=True)
while True:
    plugin.get_joint_commands()
    mujoco.mj_step(model, data, nstep=5)
    plugin.publish_step(model, data)
    hub.step(data.time)
    if any(data.ctrl):
        trial = round(data.ctrl[0] * 10)
        assert all(abs(data.ctrl - trial / 10) < 1e-8), data.ctrl
        assert all(data.qvel > 0), data.qvel
        if trial not in moved:
            print("moved", trial, flush=True)
            moved.add(trial)
    elif not moved:
        assert not any(data.qvel), data.qvel
    time.sleep(.01)
