# mujoco_ros_io

[English](../README.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md)

MuJoCo 仿真器的 ROS 2 Jazzy I/O 插件。

## 拉取发布镜像

从 `v0.1.0-rc1` 起提供 Linux AMD64 镜像。要固定版本，请将 `<digest>` 替换为 GitHub 发布说明中 `sha256:` 后的 64 位十六进制数字。

```bash
docker pull ghcr.io/ycpss91255-lab/mujoco_ros_io:v0.1.0-rc3
docker pull 'ghcr.io/ycpss91255-lab/mujoco_ros_io@sha256:<digest>'
```

## 构建与运行

```bash
bash script/verify-mujoco-base.sh
test_tools="$(bash .base/script/ci/testtools_image.sh .base)"
docker build --pull=false --build-arg "TEST_TOOLS_IMAGE=$test_tools" \
  --target runtime -t mujoco-ros-io:local .
sim="$(docker run --rm -d \
  mujoco-ros-io:local mj-up headless --steps 15000)"
docker run --rm --network "container:$sim" \
  --user 1002:1002 -e HOME=/tmp \
  --mount "type=bind,src=$PWD/config/fastdds-localhost.xml,dst=/fastdds-localhost.xml,readonly" \
  -e FASTRTPS_DEFAULT_PROFILES_FILE=/fastdds-localhost.xml \
  -e ROS_AUTOMATIC_DISCOVERY_RANGE=SYSTEM_DEFAULT -e ROS_DOMAIN_ID=73 \
  ros:jazzy bash -ec 'ros2 topic echo --once /clock rosgraph_msgs/msg/Clock
    ros2 topic echo --once /joint_states sensor_msgs/msg/JointState'
```

Dockerfile 按摘要固定已发布的 MuJoCo v0.1.0-rc3 镜像。验证脚本拉取该镜像，并将版本标签与 `config/mujoco.sha` 比对。要扩展其他基于 Noble 的 MuJoCo 镜像，请加上 `--build-arg MUJOCO_IMAGE=<image>`。Python 环境采用基础镜像的 `MJ_PYTHON`，未设置时使用 `python3`。若基础镜像使用其他账号，可在构建时设置 `MUJOCO_USER`，默认 UID:GID 为 `1000:1000`。

使用模板时，先运行 `just image base`，再运行 `just docker build -t runtime`。运行 `just image smoke` 可验证两种基础镜像。

smoke 脚本接受三个可选的环境变量。未设置或为空时使用默认值。

| 变量 | 示例 | 作用 |
| --- | --- | --- |
| `MUJOCO_ROS_IO_DOCKER_BUILDER` | `worker_1` | 改用 `docker buildx build --builder NAME --load`。默认为 `docker build`。 |
| `MUJOCO_ROS_IO_DOCKER_IMAGE_PREFIX` | `local/team` | 两个 runtime 标签使用 `local/team`，临时基础镜像使用 `local/team-noble`。默认为 `mujoco-ros-io` 和 `mujoco-noble`。请提供不含标签或 digest 的小写 repository 路径。 |
| `MUJOCO_ROS_IO_DOCKER_LABELS` | `"team=sim owner=local"` | 每个以空格分隔的 `key=value` 在每次 build 和 run 时添加一个 `--label`。key 不能为空。默认不添加 label。 |

MuJoCo rc3 会拒绝 `MJ_ROS=1`。请勿设置 `MJ_ROS`。 入口脚本加载 Jazzy 并设置隔离。MuJoCo 通过 `MJ_IO_PLUGIN=mujoco_ros_io:setup` 加载插件。ROS 发现范围默认为 `LOCALHOST`，域默认为 `73`。两个容器只需共享网络命名空间，可使用不同 UID 和独立的 IPC 命名空间。客户端启动 ROS 前，请按上例挂载相同的 XML 并设置环境变量。若需启用子网发现，启动仿真器时加上 `-e MJ_ROS_DISCOVERY_RANGE=SUBNET`，并让客户端在相同域中使用子网发现。

实际发现范围为 `LOCALHOST` 时，入口脚本会选用 `/etc/mujoco_ros_io/fastdds-localhost.xml`。即使禁用内置传输，Jazzy 的 `rmw_fastrtps_cpp` 在 ROS 设为 `LOCALHOST` 时仍会加入共享内存。因此使用随附配置时，双方都设置 `ROS_AUTOMATIC_DISCOVERY_RANGE=SYSTEM_DEFAULT`，由 XML 限制发现和数据传输只使用回环接口上的 UDPv4。入口脚本会清除 `MJ_ROS_DISCOVERY_RANGE`，让插件保留此设置。每次改为 `SYSTEM_DEFAULT` 时，入口脚本都会在标准错误流中输出一行消息，说明此变更以及 `ROS_STATIC_PEERS` 会被忽略，即使未指定静态节点也一样。此模式下，中间件会忽略 `ROS_STATIC_PEERS`，XML 将 `maxInitialPeersRange` 设为 32，与 Jazzy 的本机发现范围一致。外部节点即使设置 `ROS_STATIC_PEERS`，也无法订阅或发送命令。使用 host 网络时，同一主机的进程共享回环接口。若将 `FASTRTPS_DEFAULT_PROFILES_FILE` 设为非空路径，入口脚本会保留该设置。自定义配置若允许其他接口，即使使用 `LOCALHOST` 也可能对外开放话题与命令。`SUBNET` 不受此限制。

## 话题接口

| 方向 | 话题 | 用途 |
| --- | --- | --- |
| 发布 | `/clock` | 仿真时间 |
| 发布 | `/joint_states` | 关节状态反馈 |
| 订阅 | `/joint_command` | 支持的位置、速度或力矩关节命令 |
| 订阅 | `/cmd_vel` | 受支持底盘的速度命令 |
| 发布 | `/<camera>_color/image_raw`, `/<camera>_color/camera_info` | RGB 图像与标定信息 (`rgb8`) |
| 发布 | `/<camera>_depth/image_raw`, `/<camera>_depth/camera_info` | 深度图像与标定信息 (`32FC1`) |
| 发布 | `/<body>/scan` | 2D LiDAR 扫描 |
| 发布 | `/<body>/points` | 3D LiDAR 点云 |
| 发布 | `/<site>/data` | IMU 数据 |

IMU 姿态未知时，插件会将 `orientation` 的四个分量都设为 0，并将 `orientation_covariance[0]` 设为 `-1`。

插件需要 MuJoCo v0.1.0-rc3 的 `publish_step(model, data)`。串流和无界面模式都在每次 `mj_step` 前应用指令，步后以 `data.time` 为时间戳各发布一次 `/clock` 和 `/joint_states`，包括追赶进度时的每一步。`MJ_WS_RATE_HZ` 控制串流帧和 `OutputHub` 传感器输出。主机若未在挂载时获取 `publish_step`，首次调用 `publish()` 时插件会报错。驱动程序可以在步与步之间重置或修改模拟时间。

补步时，`/clock` 和 `/joint_states` 会在短时间内连续发布。当物理频率为 500 Hz、订阅端 QoS 历史深度为 10 时，每个话题只能保留 20 ms 的消息，即使使用 `RELIABLE` 也可能漏收。若需要每一步的数据，请根据两次读取之间的最长间隔增大订阅队列深度。仓库测试中，深度 10 约漏收 10%，深度 1024 则收到了每一步。

传感器话题采用 `/<namespace>/<sensor>/<suffix>`。命名空间默认为空，四个核心话题保持绝对名称。相机在 MJCF 名称后分别加上 `_color`、`_depth`。LiDAR 使用刚体名称，IMU 使用站点名称。传感器名称即为 `frame_id`，须符合 `[A-Za-z_][A-Za-z0-9_]*`。两种 LiDAR 输出共用同一坐标系。

将 `MJ_ROS_ARGS` 传给模拟器。以下示例各自独立。插件用 `shlex.split` 处理引号，以第一个 `__ns` 解析相对名称。每个键先应用最后一个 `-p`，再应用第一个匹配的 `-r`。用 `__node` 或 `__name` 重命名唯一的节点。核心话题可以显式重映射。重映射 `/tf` 或 `/tf_static` 不会创建发布端。六个核心名称即使未使用也会保留。最终话题重复时，插件会指出两个来源并停止启动。

相机和 IMU 的覆盖值必须是绝对话题。下例中的图像覆盖也会将标定信息移至 `/front/camera_info`。LiDAR 必须加上 `.scan` 或 `.points`，单写 `topics.robot_chassis` 无效。原始仓库场景的 IMU 站点缺少必要的 `framequat`，因此不发布 IMU 数据。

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

若模型有名为 `imu` 且通道齐全的 IMU，可用 `MJ_ROS_ARGS='--ros-args -p topics.imu:=/robot1/imu'`。

## 来源

迁移计划和 MuJoCo 接口见 [SOURCE.md](../SOURCE.md)。
[ROS 接口差异](PARITY.md)介绍本项目与 Isaac Sim 和 Gazebo 有哪些不同，以及保留这些差异的原因。

## 许可证

[Apache-2.0](../LICENSE)
