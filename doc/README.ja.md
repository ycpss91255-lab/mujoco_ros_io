# mujoco_ros_io

[English](../README.md) · [繁體中文](README.zh-TW.md) · [简体中文](README.zh-CN.md)

MuJoCo シミュレーター向けの ROS 2 Jazzy I/O プラグインです。

## リリースイメージの取得

`v0.1.0-rc1` 以降は Linux AMD64 イメージを提供します。ビルドを固定するには、`<digest>` を GitHub リリースノートの `sha256:` に続く 64 桁の十六進数に置き換えてください。

```bash
docker pull ghcr.io/ycpss91255-lab/mujoco_ros_io:v0.1.0-rc3
docker pull 'ghcr.io/ycpss91255-lab/mujoco_ros_io@sha256:<digest>'
```

## ビルドと実行

```bash
bash script/verify-mujoco-base.sh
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

Dockerfile は公開済みの MuJoCo v0.1.0-rc2 イメージをダイジェストで固定します。検証スクリプトはイメージを取得し、リビジョンラベルを `config/mujoco.sha` と照合します。別の Noble ベースの MuJoCo イメージを使うには、`--build-arg MUJOCO_IMAGE=<image>` を指定します。Python はベースイメージの `MJ_PYTHON` を使い、未設定の場合は `python3` を使います。実行ユーザーは `MUJOCO_USER` ビルド引数で指定でき、既定の UID:GID は `1000:1000` です。

テンプレートを使う場合は `just image base` に続けて `just docker build -t runtime` を実行します。`just image smoke` で両方のベースイメージを検証できます。

MuJoCo rc2 では `MJ_ROS=1` はエラーになります。`MJ_ROS` は設定しないでください。 エントリーポイントが Jazzy を読み込んで分離を設定します。MuJoCo は `MJ_IO_PLUGIN=mujoco_ros_io:setup` でプラグインを読み込みます。ROS の探索範囲の既定値は `LOCALHOST`、ドメインの既定値は `73` です。Fast DDS を使用する場合、クライアントコンテナはシミュレーターと同じ UID で実行してください。この例では既定の `MUJOCO_USER`（`1000:1000`）を使用します。`MUJOCO_USER` を変更したり、シミュレーターを `--user` 付きで起動したりする場合は、クライアントの `--user` も合わせて変更してください。サブネット探索を有効にするには、シミュレーター起動時に `-e MJ_ROS_DISCOVERY_RANGE=SUBNET` を渡し、クライアントにも同じドメインでサブネット探索を設定します。

## トピック仕様

| 方向 | トピック | 用途 |
| --- | --- | --- |
| 配信 | `/clock` | シミュレーション時刻 |
| 配信 | `/joint_states` | 関節状態のフィードバック |
| 購読 | `/joint_command` | 対応する関節の位置・速度・力指令 |
| 購読 | `/cmd_vel` | 対応するシャーシの速度指令 |
| 配信 | `/<sensor>/color/image_raw`, `/<sensor>/color/camera_info` | RGB 画像とキャリブレーション情報 |
| 配信 | `/<sensor>/depth/image_raw`, `/<sensor>/depth/camera_info` | 深度画像とキャリブレーション情報 |
| 配信 | `/<sensor>/scan` | 2D LiDAR スキャン |
| 配信 | `/<sensor>/points` | 3D LiDAR 点群 |
| 配信 | `/<sensor>/data` | IMU データ |

MuJoCo v0.1.0-rc2 は `register_output` で `OutputHub` を登録します。倉庫シーンのスモークテストでは `/camera_bot/camera` 以下のカメラを含むセンサーの全 7 トピックを検証します。

## 出典

移行計画と MuJoCo のインターフェースは [SOURCE.md](../SOURCE.md) を参照してください。
Isaac Sim や Gazebo と異なる仕様を採用した理由は、[ROS インターフェースの違い](PARITY.md)を参照してください。

## ライセンス

[Apache-2.0](../LICENSE)
