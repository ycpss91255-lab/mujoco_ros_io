# Source

The original ROS migration plan was based on
[ycpss91255-lab/mujoco @ 245e3ec8b49963ca9db0b34155647e7f08d60016](https://github.com/ycpss91255-lab/mujoco/tree/245e3ec8b49963ca9db0b34155647e7f08d60016).

## ROS 2 examples

[MuJoCo #89](https://github.com/ycpss91255-lab/mujoco/pull/89) kept the entire `example/ros2` tree and its CI in MuJoCo.
MuJoCo runs the examples against this repository's published image.
The CI step “Check Jazzy examples and mujoco_ros_io motion” runs
[`script/ci/ros_example.sh`](https://github.com/ycpss91255-lab/mujoco/blob/378c870d5ed4c983c2fe1d351120e1d2057c6897/script/ci/ros_example.sh#L6),
where `ROS_STREAM_IMAGE` defaults to `ghcr.io/ycpss91255-lab/mujoco_ros_io:v0.1.0-rc3@sha256:b9727111183f4575fea6978397a493c26979695d0686be29efe3d31125422d4e`.

[MuJoCo #102](https://github.com/ycpss91255-lab/mujoco/pull/102) records a successful run of the script with this default
and confirms receipt of color images, depth images and laser scans in the warehouse example.

| MuJoCo source | What to keep in MuJoCo |
| --- | --- |
| `example/ros2/*` | Keep all four guides and both packages, `example_app_py` and `example_app_cpp`. |
| `script/ci/ros_example.sh` | Build and test both packages with colcon. Run both probes against the simulation. |
| `script/ci/ros_motion_probe.py` | Verify that the camera bot moves more than 5 cm in the simulation stream. |
| `script/ci/ros_probe.py` | Check `/clock` and `/joint_states`. |

## ROS plugin and simulator

| MuJoCo source | Status in MuJoCo |
| --- | --- |
| `mjviz/ros.py` | MuJoCo removed this module in v0.1.0-rc2. Its ROS I/O behavior now lives in this repository's plugin. |
| `Dockerfile` | MuJoCo checks that the devel, GUI, headless and stream images are ROS-free. This repository's image adds Jazzy and the plugin. |
| `config/shell/bashrc.d/50-ros-mujoco.sh` | MuJoCo keeps this shell hook. It sources `/opt/ros/jazzy/setup.bash` only if the file is readable. |

`framework/mj_devkit/io.py` and `framework/mj_devkit/output.py` stay in MuJoCo.
The I/O loader resolves `MJ_IO_PLUGIN` as `module:function` and calls the hook
with `(model, data, config)`. A hook may return `None`. If the publisher provides a callable
`close()`, `attach_io` registers it for cleanup. `OutputHub`
dispatches sensor frames to registered subscribers.

In [MuJoCo at `378c870d`](https://github.com/ycpss91255-lab/mujoco/tree/378c870d5ed4c983c2fe1d351120e1d2057c6897),
`MJ_ROS=1` is an error and an unset `MJ_IO_PLUGIN` disables I/O plugins.
The layer selects `MJ_IO_PLUGIN=mujoco_ros_io:setup` and its entrypoint
loads Jazzy. MuJoCo reads joint state from `mj_devkit.joint_state` and
calls the publisher's optional `register_output` hook when the simulation
provides an `OutputHub`. This follows the cleanup registration step.
