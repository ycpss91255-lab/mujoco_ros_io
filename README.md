# mujoco_ros_io

[繁體中文](doc/README.zh-TW.md) · [简体中文](doc/README.zh-CN.md) · [日本語](doc/README.ja.md)

ROS 2 Jazzy I/O plugin for the MuJoCo simulator. The planned plugin will load
through `MJ_IO_PLUGIN` and receive sensor frames from MuJoCo's `OutputHub`.
The plugin image will include the ROS dependencies so the simulator image can
stay ROS-free. The scope is ROS 2 only.

## Current Status

The plugin is in development. [#2](https://github.com/ycpss91255-lab/mujoco_ros_io/issues/2)
tracks implementation, [#3](https://github.com/ycpss91255-lab/mujoco_ros_io/issues/3)
tracks the image, and [#4](https://github.com/ycpss91255-lab/mujoco_ros_io/issues/4)
tracks integration verification.

## Planned Topic Contract

| Direction | Topic or stream | Purpose |
| --- | --- | --- |
| Publish | `/clock` | Simulation time |
| Publish | `/joint_states` | Joint feedback |
| Subscribe | `/joint_command` | Interpret commands according to each joint's drive mode |
| Publish | Camera image, depth, LiDAR, IMU | Sensor data for sensors present in the scene |
| Subscribe | `/cmd_vel` | Velocity commands for scenes with a chassis |

## Planned Dependencies

- MuJoCo simulator with `MJ_IO_PLUGIN` and `OutputHub`
- ROS 2 Jazzy in the plugin image

**Difference from isaac_ros_io.** The topic contract follows
[isaac_ros_io](https://github.com/ycpss91255-lab/isaac_ros_io), which uses ROS 2
Humble. This plugin targets Jazzy.

## Origin

See [SOURCE.md](SOURCE.md) for the planned migration and the MuJoCo interface.

## License

[Apache-2.0](LICENSE)
