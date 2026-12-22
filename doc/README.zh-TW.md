# mujoco_ros_io

[English](../README.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

MuJoCo 模擬器的 ROS 2 Jazzy I/O 外掛。

## 拉取發行映像

自 `v0.1.0-rc1` 起提供 Linux AMD64 映像。若要固定版本，請將 `<digest>` 換成 GitHub 發行說明中 `sha256:` 後的 64 位十六進位數字。

```bash
docker pull ghcr.io/ycpss91255-lab/mujoco_ros_io:v0.1.0-rc1
docker pull 'ghcr.io/ycpss91255-lab/mujoco_ros_io@sha256:<digest>'
```

## 建置與執行

```bash
bash script/build-mujoco-base.sh
test_tools="$(bash .base/script/ci/testtools_image.sh .base)"
docker build --pull=false --build-arg "TEST_TOOLS_IMAGE=$test_tools" \
  --target runtime -t mujoco-ros-io:local .
sim="$(docker run --rm -d --ipc shareable \
  mujoco-ros-io:local mj-up headless --steps 15000)"
docker run --rm --network "container:$sim" --ipc "container:$sim" \
  --user 1000:1000 -e HOME=/tmp \
  -e ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST -e ROS_DOMAIN_ID=73 \
  ros:jazzy bash -ec 'ros2 topic echo --once /clock rosgraph_msgs/msg/Clock
    ros2 topic echo --once /joint_states sensor_msgs/msg/JointState'
```

Dockerfile 的預設 `MUJOCO_IMAGE` 標籤固定了 MuJoCo 版本。建置指令會取出該 SHA，並將 `stream` 目標建置為 `localhost/mujoco-stream:<sha>`。缺少該標籤時，Docker 只會在建置器所在主機上解析預設映像。要延伸其他以 Noble 為基底的 MuJoCo 映像，請加上 `--build-arg MUJOCO_IMAGE=<image>`。Python 環境採用基底映像的 `MJ_PYTHON`，未設定時使用 `python3`。若基底使用其他帳號，可在建置時設定 `MUJOCO_USER`，預設 UID:GID 為 `1000:1000`。

使用範本時，先執行 `just image base`，再執行 `just docker build -t runtime`。執行 `just image smoke` 可驗證兩種基底映像。

進入點會載入 Jazzy 並設定隔離。MuJoCo 透過 `MJ_IO_PLUGIN=mujoco_ros_io:setup` 載入外掛。ROS 探索預設為 `LOCALHOST`，網域預設為 `73`。使用 Fast DDS 時，用戶端容器的 UID 必須與模擬器相同。範例採用預設的 `MUJOCO_USER`（`1000:1000`）。如果變更 `MUJOCO_USER` 或以 `--user` 啟動模擬器，請同步調整用戶端的 `--user`。若需使用子網路探索，啟動模擬器時加上 `-e MJ_ROS_DISCOVERY_RANGE=SUBNET`，並讓用戶端在相同網域使用子網路探索。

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
