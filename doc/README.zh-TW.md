# mujoco_ros_io

[English](../README.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

MuJoCo 模擬器的 ROS 2 Jazzy I/O 外掛。

## 建置與執行

```bash
bash script/build-mujoco-base.sh
docker build --target runtime --label owner=mujoco_ros_io-3 -t mujoco-ros-io:local .
docker run --rm --label owner=mujoco_ros_io-3 --network host --ipc host \
  mujoco-ros-io:local mj-up headless --steps 15000
```

建置指令會取出 `config/mujoco.sha` 指定的 MuJoCo 版本，並將其 `stream` 目標建置為 `mujoco-stream:pinned`。要延伸其他以 Noble 為基底的 MuJoCo 映像，請加上 `--build-arg MUJOCO_IMAGE=<image>`。Python 環境採用基底映像的 `MJ_PYTHON`，未設定時使用 `python3`。若基底使用其他帳號，可在建置時設定 `MUJOCO_USER`，預設 UID:GID 為 `1000:1000`。

使用範本時，先執行 `just image base`，再執行 `just docker build -t runtime`。執行 `just image smoke` 可驗證兩種基底映像。

進入點會載入 Jazzy 並設定隔離。MuJoCo 透過 `MJ_IO_PLUGIN=mujoco_ros_io:setup` 載入外掛。ROS 探索預設為 `LOCALHOST`，網域預設為 `73`。同一主機的 ROS 用戶端請設定 `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` 和 `ROS_DOMAIN_ID=73`。若需使用子網路探索，啟動模擬器時加上 `-e MJ_ROS_DISCOVERY_RANGE=SUBNET`，並讓用戶端在相同網域使用子網路探索。

## Topic 介面

| 方向 | Topic | 用途 |
| --- | --- | --- |
| 發布 | `/clock` | 模擬時間 |
| 發布 | `/joint_states` | 關節狀態回饋 |
| 訂閱 | `/joint_command` | 支援的位置、速度或力矩關節指令 |
| 訂閱 | `/cmd_vel` | 支援底盤的速度指令 |
| 發布 | `/<sensor>/color/image_raw`, `/<sensor>/color/camera_info` | RGB 影像與校正資訊 |
| 發布 | `/<sensor>/depth/image_raw`, `/<sensor>/depth/camera_info` | 深度影像與校正資訊 |
| 發布 | `/<sensor>/scan` | 2D LiDAR 掃描 |
| 發布 | `/<sensor>/points` | 3D LiDAR 點雲 |
| 發布 | `/<sensor>/data` | IMU 資料 |

外掛已實作感測器發布端，需由 MuJoCo 透過 `register_output` 註冊 `OutputHub`。這項上游串接仍待完成。支援的底盤相機使用 `/camera_bot/camera` 作為前綴。

## 來源

遷移計畫與 MuJoCo 介面見 [SOURCE.md](../SOURCE.md)。

## 授權

[Apache-2.0](../LICENSE)
