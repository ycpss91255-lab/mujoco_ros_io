# mujoco_ros_io

[English](../README.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

MuJoCo 模擬器的 ROS 2 Jazzy I/O 外掛。外掛預計透過 `MJ_IO_PLUGIN` 載入，
並從 MuJoCo 的 `OutputHub` 接收感測器資料。外掛映像預計納入 ROS 相依套件，
讓模擬器映像維持不含 ROS。支援範圍僅限 ROS 2。

## 目前狀態

外掛開發中。[#2](https://github.com/ycpss91255-lab/mujoco_ros_io/issues/2) 追蹤實作，
[#3](https://github.com/ycpss91255-lab/mujoco_ros_io/issues/3) 追蹤映像建置，
[#4](https://github.com/ycpss91255-lab/mujoco_ros_io/issues/4) 追蹤整合驗證。

## 規劃中的 Topic 介面

| 方向 | Topic 或資料流 | 用途 |
| --- | --- | --- |
| 發布 | `/clock` | 模擬時間 |
| 發布 | `/joint_states` | 關節狀態回饋 |
| 訂閱 | `/joint_command` | 依各關節的驅動模式解讀命令 |
| 發布 | 相機影像、深度、LiDAR、IMU | 發布場景中已有的感測器資料 |
| 訂閱 | `/cmd_vel` | 有底盤的場景才接收速度命令 |

## 規劃中的相依套件

- 提供 `MJ_IO_PLUGIN` 與 `OutputHub` 的 MuJoCo 模擬器
- 外掛映像中的 ROS 2 Jazzy

**與 isaac_ros_io 的差異。** Topic 介面比照
[isaac_ros_io](https://github.com/ycpss91255-lab/isaac_ros_io)。該專案使用 ROS 2 Humble，本外掛使用 Jazzy。

## 來源

遷移計畫與 MuJoCo 介面見 [SOURCE.md](../SOURCE.md)。

## 授權

[Apache-2.0](../LICENSE)
