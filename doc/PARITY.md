# Intentional ROS interface differences

These decisions explain what to expect when moving ROS clients between MuJoCo, Isaac Sim and Gazebo.

| ID | Interface | Behavior and rationale |
| --- | --- | --- |
| 1a | Joint commands | Isaac’s [control graph](https://github.com/ycpss91255-lab/isaac_ros_io/blob/main/src/isaac_ros_io/core_graph.py) passes the full joint name, position, velocity and effort arrays from the `JointState` subscriber to the articulation controller. Each MuJoCo actuator has one control input, so [`joint_controls`](../plugin/src/bridge.rs) selects one value by drive mode. It skips unsupported targets and missing or non-finite values with rate-limited warnings so valid entries still apply. |
| 9 | Plugin loading | Isaac’s [`plugin.toml`](https://github.com/ycpss91255-lab/isaac_ros_io/blob/main/plugin.toml) enables the ROS 2 bridge and OmniGraph extensions at Kit startup. MuJoCo’s loader calls a Python function, so `MJ_IO_PLUGIN=mujoco_ros_io:setup` selects the [setup hook](../plugin/python/mujoco_ros_io/__init__.py) in the Rust/PyO3 wheel. |
| 10 | Runtime image | The [Dockerfile](../Dockerfile) pins the ROS-free MuJoCo image by digest and adds Jazzy and the plugin in the runtime stage. This keeps ROS dependencies optional for simulator users and fixes the simulator build used by the plugin. |
| 13 | ROS support | The project targets ROS 2 Jazzy for both the plugin build and runtime so they use the same ROS libraries and message definitions. ROS 1 is unsupported. |
| 14 | Examples | The `mujoco` repository keeps [the ROS 2 examples and their CI](../SOURCE.md#ros-2-examples) together so it can test the example clients against the simulator using this project’s published image. |
| 19a | Mobile base | The plugin retains `/cmd_vel` for supported chassis so mobile examples can send a `Twist` without calculating individual wheel speeds. |
| 19b | Timeout and priority | MuJoCo’s [`wheel_controls`](../plugin/src/bridge.rs) and Gazebo both stop the base after 0.5 seconds of simulation time without a valid `/cmd_vel`. Both clear the command when simulation time moves backwards and ignore non-finite values without refreshing the timeout. Only the MuJoCo [plugin](../plugin/python/mujoco_ros_io/__init__.py) gives a valid `/joint_command` priority over `/cmd_vel` for the addressed wheel in the same physics step. Gazebo’s bridge runs outside the physics loop. |
| 25a | LOCALHOST implementation | The shared target is to default to domain 0, report `LOCALHOST` and restrict the bundled UDPv4 transport to loopback. Gazebo retains `LOCALHOST` internally. The MuJoCo [entrypoint](../script/ros-io-entrypoint.sh) uses `SYSTEM_DEFAULT` with [XML unicast discovery](../config/fastdds-localhost.xml) so Jazzy’s `rmw_fastrtps_cpp` does not add shared memory across separate IPC namespaces. |
| 5a, 5b, 6a, 6b, 8, 17 | Sensor names | Isaac, Gazebo and MuJoCo use the same namespace, sensor name and suffix rule. The frame ID is the sensor name. MuJoCo splits each RGB-D camera into separate `_color` and `_depth` sensors. |
| 4c | LiDAR rate | MuJoCo publishes at 10 Hz (simulation time). The 0.1 s grid extends to negative times. The first available OutputHub step at or after each 0.1 s boundary supplies both messages with the same stamp. Isaac’s RTX LiDAR owns its scan rate. Gazebo’s `gpu_lidar` uses its own `<update_rate>`. |
| 6 | LiDAR | MuJoCo and Gazebo publish both `scan` and `points` for one LiDAR with a shared frame. Isaac publishes one type per LiDAR. |
| 19c | Transforms | Gazebo publishes `/tf` and `/tf_static`. MuJoCo defers both to v0.2. |

## Example robot sensor names

| Sensor | gazebo_ros_io (`warehouse_robot`) | mujoco_ros_io (example) |
| --- | --- | --- |
| Color camera | `/front_camera/image_raw`, `/front_camera/camera_info` | `/robot_camera_color/image_raw`, `/robot_camera_color/camera_info` |
| Depth camera | none | `/robot_camera_depth/image_raw`, `/robot_camera_depth/camera_info` |
| LiDAR | `/lidar/scan`, `/lidar/points` | `/robot_chassis/scan`, `/robot_chassis/points` |
| IMU | `/imu/data` | `/robot_imu/data` (MuJoCo v0.1.0-rc4 or later; orientation unknown, orientation_covariance[0] = -1) |

Both follow `/<namespace>/<sensor>/<suffix>`. The sensor names differ because each model names its sensors and MuJoCo adds a spawn prefix. v0.1.0 does not unify them.
