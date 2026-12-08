# Source

The planned ROS migration is based on
[ycpss91255-lab/mujoco @ 245e3ec8b49963ca9db0b34155647e7f08d60016](https://github.com/ycpss91255-lab/mujoco/tree/245e3ec8b49963ca9db0b34155647e7f08d60016).
This bootstrap does not include the migration code.

| MuJoCo source | Planned migration |
| --- | --- |
| `mjviz/ros.py` | ROS I/O behavior and the `setup_ros` hook |
| `example/ros2/*` | ROS 2 example packages |
| `script/ci/ros_example.sh` | ROS 2 example integration checks |
| `Dockerfile` | ROS-specific installation and setup for the plugin image |

The plugin consumes two interfaces that stay in MuJoCo. `framework/mj_devkit/io.py`
resolves `MJ_IO_PLUGIN` as `module:function`, calls the hook with
`(model, data, config)`, and registers the returned publisher's `close()` for
cleanup when present. `framework/mj_devkit/output.py` owns `OutputHub`, which
dispatches sensor frames to registered subscribers. Neither file is copied into
this repository.
