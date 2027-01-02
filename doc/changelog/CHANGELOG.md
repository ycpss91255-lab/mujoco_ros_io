# Changelog

## [Unreleased]

### Changed

- LiDAR now publishes `scan` and `points` together at 10 Hz (simulation time). Both use the timestamp of the first available OutputHub step at or after each 0.1 s boundary. Slower sources publish once per available step (#42).

## [v0.1.0-rc4]

### Breaking changes

- Sensor topics and frame IDs follow isaac_ros_io: `/<namespace>/<sensor>/<suffix>` with `frame_id` equal to the sensor name. Each MuJoCo camera becomes two sensors, `<camera>_color` (`rgb8`) and `<camera>_depth` (`32FC1`), each with `image_raw` and `camera_info`. The `/camera_bot/camera` special case is removed. Sensor names must match `[A-Za-z_][A-Za-z0-9_]*` and be unique; invalid or duplicate names stop startup instead of being rewritten (#41).
- Cross-host discovery is enabled only by the standard `ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET`. `MJ_ROS_DISCOVERY_RANGE` is removed and ignored. The default `ROS_DOMAIN_ID` is now `0`. An unknown range, a nonempty `ROS_STATIC_PEERS` under `LOCALHOST`, a nonempty `ROS_DISCOVERY_SERVER` or `ROS_LOCALHOST_ONLY`, a non-Fast-DDS `RMW_IMPLEMENTATION`, an invalid domain or an unreadable custom profile each stop startup with one `ros_io error:` line (#46).

### Migration

| Before (v0.1.0-rc3) | After (v0.1.0-rc4) |
| --- | --- |
| `/<sensor>/color/image_raw`, `/<sensor>/color/camera_info` | `/<sensor>_color/image_raw`, `/<sensor>_color/camera_info` |
| `/<sensor>/depth/image_raw`, `/<sensor>/depth/camera_info` | `/<sensor>_depth/image_raw`, `/<sensor>_depth/camera_info` |
| frame `<sensor>_color_optical_frame`, `<sensor>_depth_optical_frame` | frame `<sensor>_color`, `<sensor>_depth` |
| frame `<sensor>_lidar_frame`, `<sensor>_imu_frame` | frame `<sensor>` |
| warehouse `/camera_bot/camera/color/image_raw` | `/robot_camera_color/image_raw` |
| warehouse `/camera_bot/camera/color/camera_info` | `/robot_camera_color/camera_info` |
| warehouse `/camera_bot/camera/depth/image_raw` | `/robot_camera_depth/image_raw` |
| warehouse `/camera_bot/camera/depth/camera_info` | `/robot_camera_depth/camera_info` |
| warehouse `/robot_chassis/scan`, `/robot_chassis/points` | unchanged; frame `robot_chassis` |
| warehouse `/robot_imu/data` (not published by the upstream model) | `/robot_imu/data`, frame `robot_imu`, orientation unknown (`orientation_covariance[0] = -1`) |
| `MJ_ROS_DISCOVERY_RANGE=SUBNET` | `ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET` |
| default `ROS_DOMAIN_ID=73` | default `ROS_DOMAIN_ID=0` |

### Added

- `MJ_ROS_ARGS` accepts `--ros-args` with `-r` (including `__ns`, `__node`, `__name` and core topic remaps) and `-p topics.<sensor>:=/topic`, with `topics.<lidar>.scan` and `topics.<lidar>.points` for LiDARs. Topic collisions stop startup (#41).
- `core_io` configuration for `clock_topic`, `joint_states_topic`, `joint_command_topic`, `queue_size` (also used as the command depth), `publish_clock` and `publish_every_n_steps`. `trigger` and `graph_path` are validated only, and unknown keys stop setup (#23).
- Startup prints one `ros_io discovery:` line with the effective range, domain and profile, and warns when a custom Fast DDS profile is used (#46).

### Changed

- Pin the runtime and CI source checkout to MuJoCo v0.1.0-rc4 at `bf74085cf0b17e3190d15b82fee1eae9b69b6ec3`. The warehouse IMU is tested on the original model, and both mjviz listeners default to IPv4 loopback (#48).
- Apply `/joint_command` and `/cmd_vel` once before every physics step. A valid same-step wheel `/joint_command` takes priority over `/cmd_vel`, which stops after 0.5 s of simulation time (#22).
- Publish `/clock` and `/joint_states` after every physics step (every `publish_every_n_steps`) through MuJoCo's `publish_step` hook in streaming and headless modes, which requires MuJoCo v0.1.0-rc3 or later. Catch-up bursts can overflow shallow subscriber queues even with `RELIABLE`; increase the subscription history depth if you need every step. Sensor output stays on the OutputHub schedule (#36).
- Under `LOCALHOST`, same-host clients need only the shared network namespace and the same bundled profile. It uses loopback UDPv4 without shared memory, so clients may use a different UID and IPC namespace (#25).
- Sensor publishers use `RELIABLE`, keep last 10, `VOLATILE` (#24).
- Smoke tests take their Docker builder, image prefix and labels from `MUJOCO_ROS_IO_DOCKER_*` variables (#27).

### Fixed

- Under `LOCALHOST`, Fast DDS sends and receives only on loopback, so external `ROS_STATIC_PEERS` can no longer subscribe or send `/cmd_vel` or `/joint_command` (#37).
- IMU readings without orientation publish a zero quaternion with `orientation_covariance[0] = -1` (REP-145) (#44).
- At attach and reload, scalar joints without actuators or with only unsupported actuator modes are logged as warnings, and `/joint_command` is subscribed only when at least one joint is controllable (#21).

### Documentation

- Record the intentional ROS interface differences from Isaac and Gazebo in `doc/PARITY.md` (#26).
- Verify cross-host isolation and the positive wheel control on two NUCs (#30).
- Document that the ROS 2 examples and their CI stay in MuJoCo and run against this repository's published image (#19).

## [v0.1.0-rc3]

### Changed

- Pin the MuJoCo v0.1.0-rc2 image and plugin test source to revision `68c877d062372f05fe046d754aedcdf631ffd7bf` (#17).
- Propagate the warehouse driver's preparation result so rc2 starts the simulation and reports configuration errors (#17).

## [v0.1.0-rc2]

### Changed

- Pin the published MuJoCo v0.1.0-rc1 image by digest and record both its revision and image reference in release notes and image metadata (#15).
- Verify all seven warehouse sensor topics through register_output alongside clock and joint states in Docker smoke tests (#15).

## [v0.1.0-rc1]

### Added

- Set up the project, CI checks and merge queue verification (#5).
- Add the Rust ROS 2 Jazzy plugin for MuJoCo, including joint commands, wheel controls and local discovery by default (#6).
- Test wheel direction and control range clamping on the warehouse robot (#8).
- Package the plugin as a runtime layer on a pinned MuJoCo stream image (#9).
- Verify ROS topic delivery on both the pinned stream image and an Ubuntu Noble base without ROS preinstalled (#11).
- Verify OutputHub topics, controls and video during ROS-driven simulation on NUCs (#12).
