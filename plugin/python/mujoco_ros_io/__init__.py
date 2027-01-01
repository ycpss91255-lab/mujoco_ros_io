import logging
import os
import re

import mujoco

from ._native import Bridge
from .core_io import parse_core_config


_SENSOR_TOPICS = {
    "rgb": ("color/image_raw", "color_optical_frame"),
    "depth": ("depth/image_raw", "depth_optical_frame"),
    "lidar_2d": ("scan", "lidar_frame"),
    "lidar_3d": ("points", "lidar_frame"),
    "imu": ("data", "imu_frame"),
}


_SCALAR_JOINTS = (int(mujoco.mjtJoint.mjJNT_HINGE), int(mujoco.mjtJoint.mjJNT_SLIDE))
_JOINT_TRANSMISSIONS = (int(mujoco.mjtTrn.mjTRN_JOINT), int(mujoco.mjtTrn.mjTRN_JOINTINPARENT))


def _sensor_name(name):
    token = re.sub(r"[^A-Za-z0-9_]", "_", name)
    return token if token and not token[0].isdigit() else f"sensor_{token}"


def _mode(model, index):
    gain = model.actuator_gaintype[index]
    bias = model.actuator_biastype[index]
    dynamics = model.actuator_dyntype[index]
    if gain != int(mujoco.mjtGain.mjGAIN_FIXED):
        return 0
    kp = model.actuator_gainprm[index, 0]
    offset, position, velocity = model.actuator_biasprm[index, :3]
    if bias == int(mujoco.mjtBias.mjBIAS_AFFINE) and kp > 0 and offset == 0:
        if (position == -kp and velocity <= 0 and dynamics in
                (int(mujoco.mjtDyn.mjDYN_NONE), int(mujoco.mjtDyn.mjDYN_FILTEREXACT))):
            return 1
        if position == 0 and velocity == -kp and dynamics == int(mujoco.mjtDyn.mjDYN_NONE):
            return 2
    if (bias == int(mujoco.mjtBias.mjBIAS_NONE) and kp == 1
            and dynamics == int(mujoco.mjtDyn.mjDYN_NONE)):
        return 3
    return 0


def _actuators(model, names):
    targets = {}
    for index in range(model.nu):
        if model.actuator_trntype[index] not in _JOINT_TRANSMISSIONS:
            continue
        joint = model.joint(int(model.actuator_trnid[index, 0]))
        if joint.type[0] in _SCALAR_JOINTS:
            name = joint.name or f"joint_{joint.id}"
            targets.setdefault(name, []).append((index, _mode(model, index)))

    missing = []
    unsupported = []
    has_supported = False
    for name in names:
        if name not in targets:
            missing.append(name)
        elif not any(mode for _, mode in targets[name]):
            unsupported.append(name)
        else:
            has_supported = True
    logger = logging.getLogger(__name__)
    if missing:
        logger.warning("Joints without actuators: %s", ", ".join(missing))
    if unsupported:
        logger.warning("Joints with only unsupported actuator modes: %s", ", ".join(unsupported))
    return targets if has_supported else {}


def _chassis(model):
    for prefix in ("robot_", ""):
        left = prefix + "left_wheel_drive"
        right = prefix + "right_wheel_drive"
        try:
            wheels = model.actuator(left), model.actuator(right)
            model.camera(prefix + "camera")
        except KeyError:
            continue
        try:
            half_track = abs(float(model.body(left.removesuffix("_drive")).pos[1]))
        except KeyError:
            half_track = 0.12
        return wheels, half_track
    return (), 0.12


class _Plugin:
    def __init__(self, model, data, core):
        self._core = core
        self._hub = None
        self._step_hook_requested = False
        self._bridge = None
        self._model = None
        self._configure(model, data)

    def _configure(self, model, data):
        core = self._core
        wheels, half_track = _chassis(model)
        if wheels:
            for key in ("clock_topic", "joint_states_topic", "joint_command_topic"):
                if getattr(core, key).removeprefix("/") == "cmd_vel":
                    raise ValueError(f"{key} conflicts with chassis topic /cmd_vel")
        if self._bridge is not None:
            self._bridge.close()
        self._half_track = half_track
        _configure_ros_environment(os.environ)
        joints = [model.joint(index) for index in range(model.njnt)
                  if model.jnt_type[index] in _SCALAR_JOINTS]
        self._names = [joint.name or f"joint_{joint.id}" for joint in joints]
        self._bridge = Bridge(
            bool(wheels), _actuators(model, self._names), core.joint_states_topic, core.joint_command_topic,
            core.queue_size, core.clock_topic if core.publish_clock else None, core.command_depth,
        )
        self._publish_count = 0
        self._chassis_camera = (
            wheels[0].name.removesuffix("left_wheel_drive") + "camera" if wheels else None
        )
        self._model = model
        self._data = data
        self._wheels = tuple((wheel.id, *map(float, wheel.ctrlrange)) for wheel in wheels)
        self._positions = [int(joint.qposadr[0]) for joint in joints]
        self._dofs = [int(joint.dofadr[0]) for joint in joints]
        if self._hub is not None:
            self._add_sensors(self._hub)

    def _add_sensors(self, hub):
        for name, kind, _ in hub.sources:
            if kind in _SENSOR_TOPICS:
                suffix, frame_suffix = _SENSOR_TOPICS[kind]
                token = _sensor_name(name)
                topic_prefix = f"/{token}"
                fov = None
                if kind in ("rgb", "depth"):
                    fov = self._camera_fov(name)
                    if name == self._chassis_camera:
                        topic_prefix = "/camera_bot/camera"
                        token = "camera_bot_camera"
                self._bridge.add_sensor(
                    name, kind, f"{topic_prefix}/{suffix}", f"{token}_{frame_suffix}", fov
                )

    def _camera_fov(self, name):
        try:
            camera = self._model.camera(name)
        except KeyError:
            if not name.startswith("camera_") or not name[7:].isdigit():
                return None
            index = int(name[7:])
            if index >= self._model.ncam or self._model.camera(index).name:
                return None
            camera = self._model.camera(index)
        if hasattr(self._model, "cam_projection"):
            orthographic = int(self._model.cam_projection[camera.id]) != 0
        else:
            orthographic_flags = getattr(self._model, "cam_orthographic", None)
            orthographic = orthographic_flags is not None and bool(orthographic_flags[camera.id])
        if orthographic or self._model.cam_sensorsize[camera.id, 1] != 0:
            return None
        return float(camera.fovy[0])

    def register_output(self, hub):
        if self._bridge is None:
            raise RuntimeError("ROS plugin is closed")
        if self._hub is not None:
            raise RuntimeError("an OutputHub is already registered")
        self._add_sensors(hub)
        hub.register(self._publish_frame, kinds=frozenset(_SENSOR_TOPICS))
        self._hub = hub

    def _publish_frame(self, frame):
        pose = None
        if frame.kind in ("lidar_2d", "lidar_3d"):
            try:
                body = self._data.body(frame.name)
            except KeyError:
                body = None
                if frame.name.startswith("body_") and frame.name[5:].isdigit():
                    index = int(frame.name[5:])
                    if index < self._model.nbody and not self._model.body(index).name:
                        body = self._data.body(index)
            if body is not None:
                pose = body.xpos.tolist(), body.xmat.tolist()
        self._bridge.publish_frame(frame.name, frame.kind, frame.stamp, frame.data, pose)

    def get_joint_commands(self):
        if self._bridge is None:
            raise RuntimeError("ROS plugin is closed")
        controls, wheels = self._bridge.commands(self._data.time, self._half_track)
        targets = dict(controls)
        if wheels is not None:
            for (index, low, high), value in zip(self._wheels, wheels):
                targets.setdefault(index, min(high, max(low, value)))
        for index, value in targets.items():
            self._data.ctrl[index] = value
        return {}

    def publish(self, model, data):
        if self._bridge is None:
            raise RuntimeError("ROS plugin is closed")
        if not self._step_hook_requested:
            raise RuntimeError("MuJoCo v0.1.0-rc3 or later must bind publish_step during attachment")

    @property
    def publish_step(self):
        self._step_hook_requested = True
        return self._publish_step

    def _publish_step(self, model, data):
        if self._bridge is None:
            raise RuntimeError("ROS plugin is closed")
        if model is not self._model:
            self._configure(model, data)
        self._data = data
        self._publish_count += 1
        if self._publish_count % self._core.publish_every_n_steps:
            return
        self._bridge.publish_state(
            data.time, self._names, [float(data.qpos[i]) for i in self._positions],
            [float(data.qvel[i]) for i in self._dofs],
            [float(data.qfrc_actuator[i]) for i in self._dofs],
        )

    def close(self):
        if self._hub is not None:
            self._hub.unregister(self._publish_frame)
            self._hub = None
        if self._bridge is not None:
            self._bridge.close()
            self._bridge = None


def _configure_ros_environment(environment):
    discovery = environment.get("ROS_AUTOMATIC_DISCOVERY_RANGE")
    override = environment.get("MJ_ROS_DISCOVERY_RANGE")
    if override:
        discovery = override
    elif not discovery or discovery == "SUBNET":
        discovery = "LOCALHOST"
    domain = environment.get("ROS_DOMAIN_ID") or "73"
    environment["ROS_AUTOMATIC_DISCOVERY_RANGE"] = discovery
    environment["ROS_DOMAIN_ID"] = domain
    return discovery, domain


def setup(model, data, config):
    return _Plugin(model, data, parse_core_config(config))
