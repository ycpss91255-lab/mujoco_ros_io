import time

import mujoco
from mujoco_ros_io import setup

spec = mujoco.MjSpec()
body = spec.worldbody.add_body()
body.add_joint(name="smoke_joint")
body.add_geom(type=mujoco.mjtGeom.mjGEOM_SPHERE, size=[0.1, 0, 0])
model = spec.compile()
data = mujoco.MjData(model)
plugin = setup(model, data, None)
try:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        mujoco.mj_step(model, data)
        plugin.publish_step(model, data)
        time.sleep(0.02)
finally:
    plugin.close()
