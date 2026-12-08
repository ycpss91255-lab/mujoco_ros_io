# Source

The planned ROS migration is based on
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

At the pinned revision, when `MJ_IO_PLUGIN` is unset, the deprecated `MJ_ROS`
path defaults to `mjviz.ros:setup_ros`. MuJoCo needs to retire or redirect this
fallback and update its smoke-test callers before removing `mjviz/ros.py`.
Its `OutputHub` also imports `joint_state` from `mjviz.ros`. MuJoCo needs to
move that reader into a simulator-owned module and update the import before
removing the ROS module.
