import csv
import json
import os
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory

from mj_devkit.driver import MjDriver
from mj_devkit.scene import build_mjcf, load_scene


class Warehouse(MjDriver):
    def _prepare(self, cleanup):
        source = Path(self.MODEL)
        stage = cleanup.enter_context(TemporaryDirectory())
        scene = load_scene(source)
        entry = build_mjcf(scene, stage, [source.parent])
        xml = ET.parse(entry)
        root = xml.getroot()
        ET.SubElement(root.find("sensor"), "framequat", name="integration_imu_orientation",
                      objtype="site", objname="robot_imu")
        world = root.find("worldbody")
        actuators = root.find("actuator")
        for kind, key in (("position", "kp"), ("velocity", "kv"), ("motor", "gear")):
            name = f"integration_{kind}"
            body = ET.SubElement(world, "body", name=name, pos=f"0 4 {len(world) + 1}")
            ET.SubElement(body, "joint", name=name, type="hinge", damping="1")
            ET.SubElement(body, "geom", type="box", size=".1 .1 .1", mass="1")
            ET.SubElement(actuators, kind, name=name, joint=name, **{key: "1"})
        xml.write(entry, encoding="unicode")
        self.MODEL = entry
        if os.environ.get("MJ_INTEGRATION_VIDEO_MODE") == "viewer-only":
            self._attach_capture_output(cleanup)
        return super()._prepare(cleanup)

    def _attach_capture_output(self, cleanup):
        import mjviz
        from mj_devkit.output import setup_output

        previous = mjviz.setup_output

        def without_cameras(**kwargs):
            return setup_output(cameras=(), **kwargs)

        mjviz.setup_output = without_cameras
        cleanup.callback(setattr, mjviz, "setup_output", previous)

    async def main(self):
        mode = os.environ["MJ_INTEGRATION_MODE"]
        rate = self.sim.config.rate
        config = {
            "state_hz": 1 / self.sim.model.opt.timestep,
            "output_hub_hz": rate if mode in ("hook", "smoke") else None,
        }
        Path("/evidence/config.json").write_text(json.dumps(config) + "\n")
        if mode in ("main", "smoke"):
            return await super().main()
        model, data = self.sim.model, self.sim.data
        names = ["robot_left_wheel_drive", "robot_right_wheel_drive",
                 "integration_position", "integration_velocity", "integration_motor"]
        controls = [model.actuator(name).id for name in names]
        wheels = [int(model.joint(f"robot_{side}_wheel_joint").dofadr[0])
                  for side in ("left", "right")]
        pallet = min((model.body(i) for i in range(model.nbody)
                      if model.body(i).name.startswith("object_") and model.body(i).jntnum[0]),
                     key=lambda body: body.pos[0])
        with Path("/evidence/controls.csv").open("w", newline="", buffering=1) as stream:
            writer = csv.writer(stream)
            writer.writerow(["wall_ns", "sim_s", "left_ctrl", "right_ctrl", "position_ctrl",
                             "velocity_ctrl", "effort_ctrl", "left_rad_s", "right_rad_s", "pallet_x"])
            publish = self.sim.publish_io

            def sample(*args, **kwargs):
                publish(*args, **kwargs)
                writer.writerow([time.time_ns(), data.time, *data.ctrl[controls],
                                 *data.qvel[wheels], data.xpos[pallet.id, 0]])

            self.sim.publish_io = sample
            await super().main()
