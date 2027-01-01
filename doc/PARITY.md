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
| 19b | Timeout and priority | To stop driving on stale commands, [`wheel_controls`](../plugin/src/bridge.rs) sets both wheel targets to zero once the last `/cmd_vel` is 0.5 seconds old in simulation time. The [plugin](../plugin/python/mujoco_ros_io/__init__.py) uses wheel targets only for wheels without a valid `/joint_command` in that physics step. The same behavior is planned for Gazebo. Its timeout is tracked in `gazebo_ros_io#39` and remains open. |
| 25a | LOCALHOST discovery | Gazebo #34 retains `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` with `/bridge/fastdds.xml`. Both profiles restrict UDPv4 to loopback. The MuJoCo [entrypoint](../script/ros-io-entrypoint.sh) selects `/etc/mujoco_ros_io/fastdds-localhost.xml` and sets `SYSTEM_DEFAULT` so Jazzy’s `rmw_fastrtps_cpp` cannot add SHM across separate IPC namespaces. The XML supplies local unicast discovery. |
| 25b | Static peers | Gazebo #34 rejects nonempty `ROS_STATIC_PEERS` in both modes. MuJoCo preserves the value so explicit subnet discovery and custom profiles can use it. The bundled local profile relies on XML discovery, so ROS ignores the value. |
| 25c | Subnet discovery | Gazebo #34 accepts `ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET` with its network settings and selects `/bridge/fastdds-subnet.xml`. MuJoCo requires `MJ_ROS_DISCOVERY_RANGE=SUBNET` to distinguish opt-in from inherited ROS defaults. It leaves `FASTRTPS_DEFAULT_PROFILES_FILE` untouched so operators control subnet transports. |
| 25d | Custom profiles | Gazebo #34 checks the selected profile digest and rejects mismatches. MuJoCo accepts any nonempty `FASTRTPS_DEFAULT_PROFILES_FILE` to support operator-defined discovery and transports. Operators must enforce isolation in that file. |
| 25e | Startup diagnostics | Gazebo #34 reports invalid settings on stderr and has no range rewrite to announce. Its PR reports Fast DDS SHM errors during startup. MuJoCo logs each switch to `SYSTEM_DEFAULT` on stderr, always mentioning ignored static peers so users can see which discovery rules apply. The plugin separately logs the effective range and domain. |
| 5a, 5b, 6a, 6b, 8, 17 | Sensor names | Isaac, Gazebo and MuJoCo use the same namespace, sensor name and suffix rule. The frame ID is the sensor name. MuJoCo splits each RGB-D camera into separate `_color` and `_depth` sensors. |
| 6 | LiDAR | MuJoCo and Gazebo publish both `scan` and `points` for one LiDAR with a shared frame. Isaac publishes one type per LiDAR. |
| 19c | Transforms | Gazebo publishes `/tf` and `/tf_static`. MuJoCo defers both to v0.2. |

## Example robot sensor names

| Sensor | gazebo_ros_io (`warehouse_robot`) | mujoco_ros_io (example) |
| --- | --- | --- |
| Color camera | `/front_camera/image_raw`, `/front_camera/camera_info` | `/robot_camera_color/image_raw`, `/robot_camera_color/camera_info` |
| Depth camera | none | `/robot_camera_depth/image_raw`, `/robot_camera_depth/camera_info` |
| LiDAR | `/lidar/scan`, `/lidar/points` | `/robot_chassis/scan`, `/robot_chassis/points` |
| IMU | `/imu/data` | `/robot_imu/data` |

Both follow `/<namespace>/<sensor>/<suffix>`. The sensor names differ because each model names its sensors and MuJoCo adds a spawn prefix. v0.1.0 does not unify them.
