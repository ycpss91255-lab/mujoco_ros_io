# mujoco_ros_io

[繁體中文](doc/README.zh-TW.md) · [简体中文](doc/README.zh-CN.md) · [日本語](doc/README.ja.md)

ROS 2 Jazzy I/O plugin for the MuJoCo simulator.

## Build and run

```bash
bash script/build-mujoco-base.sh
docker build --target runtime --label owner=mujoco_ros_io-3 -t mujoco-ros-io:local .
docker run --rm --label owner=mujoco_ros_io-3 --network host --ipc host \
  mujoco-ros-io:local mj-up headless --steps 15000
```

The build script checks out the MuJoCo revision in `config/mujoco.sha` and builds its `stream` target as `mujoco-stream:pinned`. Use `--build-arg MUJOCO_IMAGE=<image>` to extend another Noble MuJoCo image. The Python environment is selected by the base image's `MJ_PYTHON` or `python3`. Set `MUJOCO_USER` at build time if the base uses a UID or GID other than `1000:1000`.

With the template, run `just image base`, then `just docker build -t runtime`. Run the two-base smoke test with `just image smoke`.

The entrypoint loads Jazzy and sets up isolation. MuJoCo loads the wheel through `MJ_IO_PLUGIN=mujoco_ros_io:setup`. ROS discovery defaults to `LOCALHOST` and the domain defaults to `73`. On the same host, set `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` and `ROS_DOMAIN_ID=73` for ROS clients. To enable subnet discovery, pass `-e MJ_ROS_DISCOVERY_RANGE=SUBNET` to the simulator and configure clients for subnet discovery on the same domain.

## Topics

| Direction | Topic | Purpose |
| --- | --- | --- |
| Publish | `/clock` | Simulation time |
| Publish | `/joint_states` | Joint feedback |
| Subscribe | `/joint_command` | Commands for supported joint drive modes (position, velocity or effort) |
| Subscribe | `/cmd_vel` | Velocity command for a supported chassis |
| Publish | `/<sensor>/color/image_raw`, `/<sensor>/color/camera_info` | RGB images and calibration |
| Publish | `/<sensor>/depth/image_raw`, `/<sensor>/depth/camera_info` | Depth images and calibration |
| Publish | `/<sensor>/scan` | 2D LiDAR scan |
| Publish | `/<sensor>/points` | 3D LiDAR point cloud |
| Publish | `/<sensor>/data` | IMU data |

Sensor publishers are implemented in the plugin. They require MuJoCo to register its `OutputHub` through `register_output`, which is pending upstream. A supported chassis camera uses `/camera_bot/camera` as its prefix.

## Origin

See [SOURCE.md](SOURCE.md) for the planned migration and the MuJoCo interface.

## License

[Apache-2.0](LICENSE)
