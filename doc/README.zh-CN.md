# mujoco_ros_io

[English](../README.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md)

MuJoCo 仿真器的 ROS 2 Jazzy I/O 插件。插件计划通过 `MJ_IO_PLUGIN` 加载，
并从 MuJoCo 的 `OutputHub` 接收传感器数据。插件镜像计划包含 ROS 依赖，
使仿真器镜像保持不含 ROS。支持范围仅限 ROS 2。

## 当前状态

插件正在开发。[#2](https://github.com/ycpss91255-lab/mujoco_ros_io/issues/2) 跟踪实现，
[#3](https://github.com/ycpss91255-lab/mujoco_ros_io/issues/3) 跟踪镜像构建，
[#4](https://github.com/ycpss91255-lab/mujoco_ros_io/issues/4) 跟踪集成验证。

## 计划中的话题接口

| 方向 | 话题或数据流 | 用途 |
| --- | --- | --- |
| 发布 | `/clock` | 仿真时间 |
| 发布 | `/joint_states` | 关节状态反馈 |
| 订阅 | `/joint_command` | 按各关节的驱动模式解释命令 |
| 发布 | 相机图像、深度、LiDAR、IMU | 发布场景中已有的传感器数据 |
| 订阅 | `/cmd_vel` | 有底盘的场景才接收速度命令 |

## 计划中的依赖

- 提供 `MJ_IO_PLUGIN` 和 `OutputHub` 的 MuJoCo 仿真器
- 插件镜像中的 ROS 2 Jazzy

**与 isaac_ros_io 的区别。** 话题接口参照
[isaac_ros_io](https://github.com/ycpss91255-lab/isaac_ros_io)。该项目使用 ROS 2 Humble，本插件使用 Jazzy。

## 来源

迁移计划和 MuJoCo 接口见 [SOURCE.md](../SOURCE.md)。

## 许可证

[Apache-2.0](../LICENSE)
