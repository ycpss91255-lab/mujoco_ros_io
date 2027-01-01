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
| 19b | Timeout and priority | To stop driving on stale commands, [`wheel_controls`](../plugin/src/bridge.rs) sets both wheel targets to zero once the last `/cmd_vel` is 0.5 seconds old in simulation time. The [plugin](../plugin/python/mujoco_ros_io/__init__.py) applies explicit `/joint_command` values last, so they override the addressed wheels for that step only. Gazebo’s ROS bridge does not implement this combination of timeout and priority rules. |
