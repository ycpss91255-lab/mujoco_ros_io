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

Dockerfile は公開済みの MuJoCo v0.1.0-rc3 イメージをダイジェストで固定します。検証スクリプトはイメージを取得し、リビジョンラベルを `config/mujoco.sha` と照合します。別の Noble ベースの MuJoCo イメージを使うには、`--build-arg MUJOCO_IMAGE=<image>` を指定します。Python はベースイメージの `MJ_PYTHON` を使い、未設定の場合は `python3` を使います。実行ユーザーは `MUJOCO_USER` ビルド引数で指定でき、既定の UID:GID は `1000:1000` です。

テンプレートを使う場合は `just image base` に続けて `just docker build -t runtime` を実行します。`just image smoke` で両方のベースイメージを検証できます。

smoke スクリプトは 3 つの任意の環境変数を受け付けます。未設定または空の場合は既定値を使います。

| 変数 | 例 | 効果 |
| --- | --- | --- |
| `MUJOCO_ROS_IO_DOCKER_BUILDER` | `worker_1` | `docker buildx build --builder NAME --load` を使います。既定は `docker build` です。 |
| `MUJOCO_ROS_IO_DOCKER_IMAGE_PREFIX` | `local/team` | 2 つの runtime タグに `local/team`、一時ベースに `local/team-noble` を使います。既定は `mujoco-ros-io` と `mujoco-noble` です。タグや digest を含まない小文字の repository パスを指定してください。 |
| `MUJOCO_ROS_IO_DOCKER_LABELS` | `"team=sim owner=local"` | 空白区切りの `key=value` ごとに、各 build と run へ `--label` を 1 つ追加します。key は空にできません。既定ではラベルを追加しません。 |

MuJoCo rc3 では `MJ_ROS=1` はエラーになります。`MJ_ROS` は設定しないでください。 エントリーポイントが Jazzy を読み込んで分離を設定します。MuJoCo は `MJ_IO_PLUGIN=mujoco_ros_io:setup` でプラグインを読み込みます。ROS の探索範囲の既定値は `LOCALHOST`、ドメインの既定値は `73` です。両コンテナはネットワーク名前空間を共有し、異なる UID と独立した IPC 名前空間を使用できます。クライアントでは ROS の起動前に上の例のように同じ XML をマウントし、環境変数を設定してください。サブネット探索を有効にするには、シミュレーター起動時に `-e MJ_ROS_DISCOVERY_RANGE=SUBNET` を渡し、クライアントにも同じドメインでサブネット探索を設定します。

探索範囲が `LOCALHOST` の場合、エントリーポイントは `/etc/mujoco_ros_io/fastdds-localhost.xml` を選択します。組み込みトランスポートを無効にしても、Jazzy の `rmw_fastrtps_cpp` は ROS の `LOCALHOST` 設定で共有メモリを追加します。付属の設定を使う場合は双方で `ROS_AUTOMATIC_DISCOVERY_RANGE=SYSTEM_DEFAULT` を指定し、XML で探索とデータ転送をループバックの UDPv4 に限定します。プラグインがこの設定を維持するよう、エントリーポイントは `MJ_ROS_DISCOVERY_RANGE` を解除します。エントリーポイントは `SYSTEM_DEFAULT` に切り替えるたびに、静的ピアの指定の有無にかかわらず、変更内容と `ROS_STATIC_PEERS` が無視されることを標準エラーに 1 行で出力します。このモードではミドルウェアは `ROS_STATIC_PEERS` を無視します。XML の `maxInitialPeersRange` は Jazzy のローカル探索範囲に合わせて 32 に設定しています。外部ノードは `ROS_STATIC_PEERS` を指定しても購読やコマンド送信ができません。host ネットワークでは同じホストのプロセスがループバックを共有します。`FASTRTPS_DEFAULT_PROFILES_FILE` に空でないパスを指定すると、その設定が優先されます。他のインターフェースを許可すると、`LOCALHOST` でもトピックやコマンドが外部に公開される場合があります。`SUBNET` にはこの制限を適用しません。

## トピック仕様

| 方向 | トピック | 用途 |
| --- | --- | --- |
| 配信 | `/clock` | シミュレーション時刻 |
| 配信 | `/joint_states` | 関節状態のフィードバック |
| 購読 | `/joint_command` | 対応する関節の位置・速度・力指令 |
| 購読 | `/cmd_vel` | 対応するシャーシの速度指令 |
| 配信 | `/<camera>_color/image_raw`, `/<camera>_color/camera_info` | RGB 画像とキャリブレーション情報 (`rgb8`) |
| 配信 | `/<camera>_depth/image_raw`, `/<camera>_depth/camera_info` | 深度画像とキャリブレーション情報 (`32FC1`) |
| 配信 | `/<body>/scan` | 2D LiDAR スキャン |
| 配信 | `/<body>/points` | 3D LiDAR 点群 |
| 配信 | `/<site>/data` | IMU データ |

IMU の姿勢が不明な場合、プラグインは `orientation` の 4 成分をすべて 0 にし、`orientation_covariance[0]` を `-1` に設定します。

プラグインには MuJoCo v0.1.0-rc3 の `publish_step(model, data)` が必要です。ストリーミングとヘッドレスの両方で、各 `mj_step` の前に指令を適用し、直後の `data.time` を使って `/clock` と `/joint_states` を各 1 回配信します。遅れを取り戻すための各ステップも同様です。`MJ_WS_RATE_HZ` はストリームのフレームと `OutputHub` のセンサー出力を制御します。ホストが接続時に `publish_step` を取得しない場合、最初の `publish()` でエラーになります。ドライバーはステップ間でシミュレーション時間をリセットまたは変更できます。

遅れを取り戻す際には `/clock` と `/joint_states` が短時間に集中して配信されます。物理更新が 500 Hz の場合、購読側の QoS 履歴の深さが 10 だと各トピックで 20 ms 分しか保持できず、`RELIABLE` でも取りこぼすことがあります。全ステップが必要な場合は、読み取り間隔の最大値に合わせて購読キューを深くしてください。倉庫テストでは深さ 10 で約 10% を取りこぼし、深さ 1024 で全ステップを受信できました。

センサーのトピックは `/<namespace>/<sensor>/<suffix>` です。名前空間の既定値は空で、4 つのコアトピックは絶対名のままです。カメラは MJCF 名に `_color` と `_depth` を付けます。LiDAR はボディ名、IMU はサイト名を使います。センサー名は `frame_id` と同じで、`[A-Za-z_][A-Za-z0-9_]*` に一致する必要があります。LiDAR の両出力はフレームを共有します。

シミュレーターに `MJ_ROS_ARGS` を渡します。各例は独立しています。引用符は `shlex.split` で処理し、相対名は最初の `__ns` で解決します。キーごとに最後の `-p` を適用し、次に最初に一致する `-r` を適用します。`__node` または `__name` でプラグインの単一ノードを改名できます。コアトピックも明示的にリマップできます。`/tf` と `/tf_static` をリマップしても配信は始まりません。未使用でもコアの 6 名は予約されます。解決後のトピックが重複すると、両方の発生元を表示して起動を中止します。

カメラと IMU の上書きには絶対名を指定します。下の画像の例では校正情報も `/front/camera_info` に移ります。LiDAR には `.scan` または `.points` が必要で、`topics.robot_chassis` だけでは無効です。標準の倉庫シーンでは IMU サイトに必要な `framequat` がないため、IMU データは配信されません。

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

必要なチャンネルを備えた `imu` という IMU があるモデルでは、`MJ_ROS_ARGS='--ros-args -p topics.imu:=/robot1/imu'` を使えます。

## 出典

移行計画と MuJoCo のインターフェースは [SOURCE.md](../SOURCE.md) を参照してください。
Isaac Sim や Gazebo と異なる仕様を採用した理由は、[ROS インターフェースの違い](PARITY.md)を参照してください。

## ライセンス

[Apache-2.0](../LICENSE)
