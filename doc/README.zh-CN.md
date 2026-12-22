# mujoco_ros_io

[English](../README.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md)

MuJoCo 仿真器的 ROS 2 Jazzy I/O 插件。

## 拉取发布镜像

从 `v0.1.0-rc1` 起提供 Linux AMD64 镜像。要固定版本，请将 `<digest>` 替换为 GitHub 发布说明中 `sha256:` 后的 64 位十六进制数字。

```bash
docker pull ghcr.io/ycpss91255-lab/mujoco_ros_io:v0.1.0-rc1
docker pull 'ghcr.io/ycpss91255-lab/mujoco_ros_io@sha256:<digest>'
```

## 构建与运行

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

Dockerfile 的默认 `MUJOCO_IMAGE` 标签固定了 MuJoCo 版本。构建脚本会检出该 SHA，并将 `stream` 目标构建为 `localhost/mujoco-stream:<sha>`。缺少该标签时，Docker 只会在构建器所在主机上解析默认镜像。要扩展其他基于 Noble 的 MuJoCo 镜像，请加上 `--build-arg MUJOCO_IMAGE=<image>`。Python 环境采用基础镜像的 `MJ_PYTHON`，未设置时使用 `python3`。若基础镜像使用其他账号，可在构建时设置 `MUJOCO_USER`，默认 UID:GID 为 `1000:1000`。

使用模板时，先运行 `just image base`，再运行 `just docker build -t runtime`。运行 `just image smoke` 可验证两种基础镜像。

入口脚本加载 Jazzy 并设置隔离。MuJoCo 通过 `MJ_IO_PLUGIN=mujoco_ros_io:setup` 加载插件。ROS 发现范围默认为 `LOCALHOST`，域默认为 `73`。使用 Fast DDS 时，客户端容器的 UID 必须与仿真器相同。示例采用默认的 `MUJOCO_USER`（`1000:1000`）。如果修改 `MUJOCO_USER` 或通过 `--user` 启动仿真器，请同步调整客户端的 `--user`。若需启用子网发现，启动仿真器时加上 `-e MJ_ROS_DISCOVERY_RANGE=SUBNET`，并让客户端在相同域中使用子网发现。

## 话题接口

| 方向 | 话题 | 用途 |
| --- | --- | --- |
| 发布 | `/clock` | 仿真时间 |
| 发布 | `/joint_states` | 关节状态反馈 |
| 订阅 | `/joint_command` | 支持的位置、速度或力矩关节命令 |
| 订阅 | `/cmd_vel` | 受支持底盘的速度命令 |
| 发布 | `/<sensor>/color/image_raw`, `/<sensor>/color/camera_info` | RGB 图像与标定信息 |
| 发布 | `/<sensor>/depth/image_raw`, `/<sensor>/depth/camera_info` | 深度图像与标定信息 |
| 发布 | `/<sensor>/scan` | 2D LiDAR 扫描 |
| 发布 | `/<sensor>/points` | 3D LiDAR 点云 |
| 发布 | `/<sensor>/data` | IMU 数据 |

插件已实现传感器发布端，需要 MuJoCo 通过 `register_output` 注册 `OutputHub`。这项上游集成仍待完成。受支持的底盘相机使用 `/camera_bot/camera` 作为前缀。

## 来源

迁移计划和 MuJoCo 接口见 [SOURCE.md](../SOURCE.md)。

## 许可证

[Apache-2.0](../LICENSE)
