# Source

The original ROS migration plan was based on
[ycpss91255-lab/mujoco @ 245e3ec8b49963ca9db0b34155647e7f08d60016](https://github.com/ycpss91255-lab/mujoco/tree/245e3ec8b49963ca9db0b34155647e7f08d60016).

| MuJoCo source | Planned migration |
| --- | --- |
| `mjviz/ros.py` | ROS I/O behavior and the `setup_ros` hook |
| `example/ros2/*` | ROS 2 example packages |
| `script/ci/ros_example.sh` | ROS 2 example integration checks |
| `script/ci/ros_motion_probe.py` | Motion probe invoked by `ros_example.sh` |
| `script/ci/ros_probe.py` | ROS clock and joint-state checks currently invoked by MuJoCo's stream smoke test |
| `Dockerfile` | ROS-specific installation and setup for the plugin image |
| `config/shell/bashrc.d/50-ros-mujoco.sh` | Review Jazzy environment setup for the plugin image and keep the MuJoCo vendor binary path with the component that needs it |

`framework/mj_devkit/io.py` and `framework/mj_devkit/output.py` stay in MuJoCo.
The I/O loader resolves `MJ_IO_PLUGIN` as `module:function` and calls the hook
with `(model, data, config)`. A hook may return `None`. Every returned publisher
must provide `close()`, which `attach_io` registers for cleanup. `OutputHub`
dispatches sensor frames to registered subscribers.

In [MuJoCo v0.1.0-rc2](https://github.com/ycpss91255-lab/mujoco/tree/68c877d062372f05fe046d754aedcdf631ffd7bf),
`MJ_ROS=1` is an error and an unset `MJ_IO_PLUGIN` disables I/O plugins.
The layer selects `MJ_IO_PLUGIN=mujoco_ros_io:setup` and its entrypoint
loads Jazzy. MuJoCo reads joint state from `mj_devkit.joint_state` and
calls `register_output` with the simulation's `OutputHub` after registering
the publisher's cleanup callback.
