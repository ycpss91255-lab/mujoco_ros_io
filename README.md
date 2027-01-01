# mujoco_ros_io

[繁體中文](doc/README.zh-TW.md) · [简体中文](doc/README.zh-CN.md) · [日本語](doc/README.ja.md)

ROS 2 Jazzy I/O plugin for the MuJoCo simulator.

## Pull a release image

Linux AMD64 images are available from `v0.1.0-rc1` onward. To pin an exact build, replace `<digest>` with the 64 hexadecimal digits after `sha256:` in the GitHub release notes.

```bash
docker pull ghcr.io/ycpss91255-lab/mujoco_ros_io:v0.1.0-rc4
docker pull 'ghcr.io/ycpss91255-lab/mujoco_ros_io@sha256:<digest>'
```

## Build and run

```bash
bash script/verify-mujoco-base.sh
test_tools="$(bash .base/script/ci/testtools_image.sh .base)"
docker build --pull=false --build-arg "TEST_TOOLS_IMAGE=$test_tools" \
  --target runtime -t mujoco-ros-io:local .
sim="$(docker run --rm -d \
  mujoco-ros-io:local mj-up headless --steps 15000)"
docker run --rm --network "container:$sim" \
  --user 1002:1002 -e HOME=/tmp \
  -v "$PWD/config/fastdds-localhost.xml:/etc/mujoco_ros_io/fastdds-localhost.xml:ro" \
  -v "$PWD/script/ros-io-entrypoint.sh:/entrypoint.sh:ro" \
  -e ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST -e ROS_DOMAIN_ID=0 \
  --entrypoint bash ros:jazzy -ec 'source /entrypoint.sh
    ros2 topic echo --once /clock rosgraph_msgs/msg/Clock
    ros2 topic echo --once /joint_states sensor_msgs/msg/JointState'
```

The Dockerfile pins the published MuJoCo v0.1.0-rc4 image by digest. The verification script pulls that image and checks its revision label against `config/mujoco.sha`. Use `--build-arg MUJOCO_IMAGE=<image>` to extend another Noble MuJoCo image. The Python environment is selected by the base image's `MJ_PYTHON` or `python3`. Set `MUJOCO_USER` at build time if the base uses a UID or GID other than `1000:1000`.

With the template, run `just image base`, then `just docker build -t runtime`. Run the two-base smoke test with `just image smoke`.

The smoke scripts accept three optional environment variables. Unset or empty values use the defaults.

| Variable | Example | Effect |
| --- | --- | --- |
| `MUJOCO_ROS_IO_DOCKER_BUILDER` | `worker_1` | Use `docker buildx build --builder NAME --load`. The default is `docker build`. |
| `MUJOCO_ROS_IO_DOCKER_IMAGE_PREFIX` | `local/team` | Use `local/team` for both runtime tags and `local/team-noble` for the temporary base. Defaults are `mujoco-ros-io` and `mujoco-noble`. Supply a lowercase repository path without a tag or digest. |
| `MUJOCO_ROS_IO_DOCKER_LABELS` | `"team=sim owner=local"` | Add one `--label` per space-separated `key=value` pair to each build and run. Keys must be nonempty. No labels are added by default. |

Both mjviz listeners default to IPv4 loopback. The recording viewer shares the simulator’s network namespace. For a viewer across a published port or another network namespace, set `MJ_WS_BIND` to a reachable IPv4 address in the simulator or use `MJ_WS_BIND=all` on a trusted network.

MuJoCo rc4 rejects `MJ_ROS=1`. Leave `MJ_ROS` unset. The entrypoint loads Jazzy and sets up isolation. MuJoCo loads the wheel through `MJ_IO_PLUGIN=mujoco_ros_io:setup`. ROS discovery defaults to `LOCALHOST` and the domain defaults to `0`. The containers share a network namespace and use different UIDs with separate IPC namespaces. Before starting ROS on the peer, mount the same XML and set the environment variables as shown above. Replace `MJ_ROS_DISCOVERY_RANGE=SUBNET` with `ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET` on the simulator and configure clients for the same domain and range. The old variable is ignored. `SUBNET` uses native ROS discovery and preserves `ROS_STATIC_PEERS`. With the default `LOCALHOST`, a nonempty `ROS_STATIC_PEERS` stops startup.

The entrypoint reports the range, domain and profile. Interactive shells started with `docker exec` also load these settings. For `LOCALHOST`, both sides use `SYSTEM_DEFAULT` internally so Jazzy’s `rmw_fastrtps_cpp` leaves discovery and data transfer on loopback UDPv4 without adding shared memory. The bundled XML sets `maxInitialPeersRange` to 32. Host networking shares loopback with host processes.

Empty values use defaults. Only `LOCALHOST` and `SUBNET` are valid. Set `ROS_DOMAIN_ID` to a decimal integer from 0 to 232 without leading zeros. Leave `ROS_DISCOVERY_SERVER` and `ROS_LOCALHOST_ONLY` unset. Only `rmw_fastrtps_cpp` is supported. A custom `FASTRTPS_DEFAULT_PROFILES_FILE` must be a readable regular file. A custom path triggers a warning before the discovery log and makes isolation your responsibility. Explicitly selecting the bundled path in `LOCALHOST` uses the default behavior.

Direct `docker exec <container> ros2 ...` bypasses both the entrypoint and bashrc. It inherits Docker’s configured environment without the runtime profile setup, validation or log. For non-interactive clients, run the entrypoint explicitly as below. The runtime image may lack the ROS CLI, so use the separate Jazzy client above for CLI commands.

```bash
docker exec "$sim" /usr/local/lib/base/entrypoint.sh printenv ROS_AUTOMATIC_DISCOVERY_RANGE ROS_DOMAIN_ID
```

## Topics

| Direction | Topic | Purpose |
| --- | --- | --- |
| Publish | `/clock` | Simulation time |
| Publish | `/joint_states` | Joint feedback |
| Subscribe | `/joint_command` | Commands for supported joint drive modes (position, velocity or effort) |
| Subscribe | `/cmd_vel` | Velocity command for a supported chassis |
| Publish | `/<camera>_color/image_raw`, `/<camera>_color/camera_info` | RGB images and calibration (`rgb8`) |
| Publish | `/<camera>_depth/image_raw`, `/<camera>_depth/camera_info` | Depth images and calibration (`32FC1`) |
| Publish | `/<body>/scan` | 2D LiDAR scan |
| Publish | `/<body>/points` | 3D LiDAR point cloud |
| Publish | `/<site>/data` | IMU data |

With MuJoCo rc4, an accelerometer and a gyro on the same site provide IMU data even without a frame quaternion. When IMU orientation is unknown, the plugin sets all four components of `orientation` to zero and `orientation_covariance[0]` to `-1`.

The plugin requires the `publish_step(model, data)` hook introduced in MuJoCo v0.1.0-rc3. In streaming and headless runs, MuJoCo applies commands before each `mj_step`. The plugin then publishes `/clock` and `/joint_states` once with the resulting `data.time`, including every catch-up step. `MJ_WS_RATE_HZ` controls stream frames and sensor output through `OutputHub`. A host that never retrieves `publish_step` during attachment raises an error on the first `publish()`. Drivers may reset or change simulation time between steps.

LiDAR publishes at 10 Hz (simulation time). The 0.1 s grid extends to negative simulation times. For a run starting at zero, the first boundary is 0.1 s. Each body publishes `scan` and `points` with the same timestamp from the first `OutputHub` step at or after each 0.1 s boundary. With a 7 ms timestep in headless mode, the first two stamps are 0.105 and 0.203 s. In streaming mode, the plugin checks each stream frame. Catch-up physics steps between frames produce no extra LiDAR output. Below 10 Hz, each available step produces at most one pair. Missed scans are never replayed. A backward time jump restarts the schedule on the same grid. Cameras and IMUs still follow `OutputHub`.

Catch-up steps can publish bursts of `/clock` and `/joint_states`. At 500 Hz, a subscriber with a QoS history depth of 10 buffers only 20 ms per topic and can miss messages even with `RELIABLE`. If you need every step, increase the subscription depth to cover the longest delay between reads. In the warehouse test, depth 10 missed about 10% of messages and depth 1024 received every step.

Sensor topics follow `/<namespace>/<sensor>/<suffix>`. The namespace defaults to empty. The four core topics stay absolute. The MJCF camera name gains `_color` and `_depth`. LiDAR uses the body name and IMU uses the site name. Each sensor name is its `frame_id` and must match `[A-Za-z_][A-Za-z0-9_]*`. Both LiDAR outputs share one frame.

Set `MJ_ROS_ARGS` on the simulator. Each example stands alone. The plugin uses `shlex.split` for quoting. The first `__ns` sets the namespace for relative names. The last `-p` per key wins, then the first matching `-r` applies. Use `__node` or `__name` to rename the single node. Core topics accept explicit remaps. Remapping `/tf` or `/tf_static` creates no publishers. All six core names are reserved even when unused. If any final topics collide, startup fails and reports both sources.

Camera and IMU overrides require absolute topics. The image override below also moves calibration to `/front/camera_info`. LiDAR requires the `.scan` or `.points` suffix. A bare `topics.robot_chassis` is invalid. The stock warehouse publishes `/robot_imu/data` with unknown orientation because the IMU site lacks a `framequat`.

```sh
export MJ_ROS_ARGS='--ros-args -r __ns:=/robot1'
export MJ_ROS_ARGS='--ros-args -r /robot_chassis/scan:=/laser'
export MJ_ROS_ARGS='--ros-args -p topics.robot_camera_color:=/front/image'
export MJ_ROS_ARGS='--ros-args -r __node:=bridge1'
export MJ_ROS_ARGS='--ros-args -r __name:=bridge1'
export MJ_ROS_ARGS='--ros-args -r /cmd_vel:=/robot1/cmd_vel -r /clock:=/sim/clock'
export MJ_ROS_ARGS='--ros-args -r /joint_command:=/robot1/joint_command -r /joint_states:=/robot1/joint_states'
export MJ_ROS_ARGS='--ros-args -r /tf:=/robot1/tf -r /tf_static:=/robot1/tf_static'
export MJ_ROS_ARGS='--ros-args -p topics.robot_chassis.scan:=/laser -p topics.robot_chassis.points:=/cloud'
```

For a model with a complete IMU named `imu`, use `MJ_ROS_ARGS='--ros-args -p topics.imu:=/robot1/imu'`.

## Origin

See [SOURCE.md](SOURCE.md) for the planned migration and the MuJoCo interface.
See [intentional ROS interface differences](doc/PARITY.md) for a comparison with Isaac Sim and Gazebo.

## License

[Apache-2.0](LICENSE)
