# mujoco_ros_io

[English](../README.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

MuJoCo 模擬器的 ROS 2 Jazzy I/O 外掛。

## 拉取發行映像

自 `v0.1.0-rc1` 起提供 Linux AMD64 映像。若要固定版本，請將 `<digest>` 換成 GitHub 發行說明中 `sha256:` 後的 64 位十六進位數字。

```bash
docker pull ghcr.io/ycpss91255-lab/mujoco_ros_io:v0.1.0-rc4
docker pull 'ghcr.io/ycpss91255-lab/mujoco_ros_io@sha256:<digest>'
```

## 建置與執行

```bash
bash script/verify-mujoco-base.sh
test_tools="$(bash .base/script/ci/testtools_image.sh .base)"
docker build --pull=false --build-arg "TEST_TOOLS_IMAGE=$test_tools" \
  --target runtime -t mujoco-ros-io:local .
sim="$(docker run --rm -d \
  mujoco-ros-io:local mj-up headless --steps 15000)"
docker run --rm --network "container:$sim" \
  --user 1002:1002 -e HOME=/tmp \
  -v "$PWD/config/fastdds-localhost.xml:/etc/mujoco_ros_io/fastdds-localhost.xml:ro" \
  -v "$PWD/script/ros-io-entrypoint.sh:/entrypoint.sh:ro" \
  -e ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST -e ROS_DOMAIN_ID=0 \
  --entrypoint bash ros:jazzy -ec 'source /entrypoint.sh
    ros2 topic echo --once /clock rosgraph_msgs/msg/Clock
    ros2 topic echo --once /joint_states sensor_msgs/msg/JointState'
```

Dockerfile 以摘要固定已發布的 MuJoCo v0.1.0-rc4 映像。驗證指令會拉取映像，並將版本標籤與 `config/mujoco.sha` 比對。要延伸其他以 Noble 為基底的 MuJoCo 映像，請加上 `--build-arg MUJOCO_IMAGE=<image>`。Python 環境採用基底映像的 `MJ_PYTHON`，未設定時使用 `python3`。若基底使用其他帳號，可在建置時設定 `MUJOCO_USER`，預設 UID:GID 為 `1000:1000`。

使用範本時，先執行 `just image base`，再執行 `just docker build -t runtime`。執行 `just image smoke` 可驗證兩種基底映像。

smoke 腳本接受三個選用的環境變數。未設定或空值時使用預設值。

| 變數 | 範例 | 作用 |
| --- | --- | --- |
| `MUJOCO_ROS_IO_DOCKER_BUILDER` | `worker_1` | 改用 `docker buildx build --builder NAME --load`。預設為 `docker build`。 |
| `MUJOCO_ROS_IO_DOCKER_IMAGE_PREFIX` | `local/team` | 兩個 runtime 標籤使用 `local/team`，暫時基底使用 `local/team-noble`。預設為 `mujoco-ros-io` 與 `mujoco-noble`。請提供不含標籤或 digest 的小寫 repository 路徑。 |
| `MUJOCO_ROS_IO_DOCKER_LABELS` | `"team=sim owner=local"` | 每個以空白分隔的 `key=value` 在每次 build 與 run 加上一個 `--label`。key 不可為空。預設不加 label。 |

mjviz 的兩個監聽器預設只監聽 IPv4 回送介面。錄影用的檢視器與模擬器共用網路命名空間。若檢視器透過發布的連接埠或從其他網路命名空間連線，請在模擬器中將 `MJ_WS_BIND` 設為可達的 IPv4 位址，或在可信任的網路中使用 `MJ_WS_BIND=all`。

MuJoCo rc4 會拒絕 `MJ_ROS=1`。請勿設定 `MJ_ROS`。 進入點會載入 Jazzy 並設定隔離。MuJoCo 透過 `MJ_IO_PLUGIN=mujoco_ros_io:setup` 載入外掛。ROS 探索預設為 `LOCALHOST`，網域預設為 `0`。兩個容器只須共用網路命名空間，可使用不同 UID 和獨立的 IPC 命名空間。用戶端啟動 ROS 前，請依上例掛載相同的 XML 並設定環境變數。請將模擬器的 `MJ_ROS_DISCOVERY_RANGE=SUBNET` 改成 `ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET`，並讓用戶端使用相同網域與探索範圍。舊變數已無效。`SUBNET` 使用 ROS 原生探索並保留 `ROS_STATIC_PEERS`。預設的 `LOCALHOST` 若收到非空的 `ROS_STATIC_PEERS`，會拒絕啟動。

進入點會印出探索範圍、網域和設定檔路徑。`docker exec` 啟動的互動式 shell 也會載入這些設定。`LOCALHOST` 下雙方內部使用 `SYSTEM_DEFAULT`，讓探索與資料傳輸只走 loopback UDPv4，避免 Jazzy 的 `rmw_fastrtps_cpp` 加入共享記憶體。內建 XML 將 `maxInitialPeersRange` 設為 32。host 網路會與主機程序共用 loopback。

空字串視為未設定。探索範圍只接受 `LOCALHOST` 和 `SUBNET`。`ROS_DOMAIN_ID` 須為 0 到 232 的十進位整數，不可加前導零。請勿設定 `ROS_DISCOVERY_SERVER` 和 `ROS_LOCALHOST_ONLY`。只支援 `rmw_fastrtps_cpp`。自訂的 `FASTRTPS_DEFAULT_PROFILES_FILE` 須為可讀的一般檔案，進入點會先警告再印出探索設定，隔離由使用者負責。在 `LOCALHOST` 明確指定內建路徑仍採預設行為。

直接執行 `docker exec <container> ros2 ...` 會略過進入點和 bashrc，只繼承 Docker 設定的環境，沒有設定檔初始化、驗證或紀錄。非互動式用戶端請如下明確呼叫進入點。執行映像可能沒有 ROS CLI，需使用 CLI 時請用上方獨立的 Jazzy 容器。

```bash
docker exec "$sim" /usr/local/lib/base/entrypoint.sh printenv ROS_AUTOMATIC_DISCOVERY_RANGE ROS_DOMAIN_ID
```

## Topic 介面

| 方向 | Topic | 用途 |
| --- | --- | --- |
| 發布 | `/clock` | 模擬時間 |
| 發布 | `/joint_states` | 關節狀態回饋 |
| 訂閱 | `/joint_command` | 支援的位置、速度或力矩關節指令 |
| 訂閱 | `/cmd_vel` | 支援底盤的速度指令 |
| 發布 | `/<camera>_color/image_raw`, `/<camera>_color/camera_info` | RGB 影像與校正資訊 (`rgb8`) |
| 發布 | `/<camera>_depth/image_raw`, `/<camera>_depth/camera_info` | 深度影像與校正資訊 (`32FC1`) |
| 發布 | `/<body>/scan` | 2D LiDAR 掃描 |
| 發布 | `/<body>/points` | 3D LiDAR 點雲 |
| 發布 | `/<site>/data` | IMU 資料 |

MuJoCo rc4 只要同一個 site 有加速度計和陀螺儀，即使沒有姿態四元數也會提供 IMU 資料。IMU 姿態未知時，外掛會將 `orientation` 的四個分量都設為 0，並將 `orientation_covariance[0]` 設為 `-1`。

外掛需要 MuJoCo v0.1.0-rc3 引入的 `publish_step(model, data)`。串流與無介面模式都在每次 `mj_step` 前套用指令，步後以 `data.time` 為時間戳各發布一次 `/clock` 和 `/joint_states`，補跑的每一步也一樣。`MJ_WS_RATE_HZ` 控制串流影格與 `OutputHub` 感測器輸出。主機若未在掛載時取得 `publish_step`，首次呼叫 `publish()` 時外掛會回報錯誤。驅動程式可在步與步之間重設或修改模擬時間。

LiDAR 以 10 Hz（模擬時間）發布。每 0.1 秒的時間邊界也適用於負模擬時間。從零開始時，第一個邊界為 0.1 秒。每個機體在每個 0.1 秒邊界當下或之後的第一個 `OutputHub` 步驟，同時發布時間戳相同的 `scan` 與 `points`。無介面模式下若步長為 7 毫秒，前兩筆時間戳為 0.105 與 0.203 秒。串流模式下，外掛逐幀判斷是否發布。影格之間的物理補步不會額外發布 LiDAR 資料。若串流或物理更新低於 10 Hz，每步最多發布一對，不補發漏掉的掃描。模擬時間倒退時，依原本的時間邊界重新排程。相機與 IMU 仍跟隨 `OutputHub`。

補步時，`/clock` 和 `/joint_states` 會在短時間內連續發布。當物理頻率為 500 Hz、訂閱端 QoS 歷史深度為 10 時，每個主題只能保留 20 ms 的訊息，即使使用 `RELIABLE` 也可能漏收。若需要每一步的資料，請依兩次讀取之間的最長間隔加深訂閱佇列。倉庫測試中，深度 10 約漏收 10%，深度 1024 則收到每一步。

感測器主題採用 `/<namespace>/<sensor>/<suffix>`。命名空間預設為空，四個核心主題維持絕對名稱。相機在 MJCF 名稱後分別加上 `_color`、`_depth`。LiDAR 使用剛體名稱，IMU 使用站點名稱。感測器名稱即為 `frame_id`，須符合 `[A-Za-z_][A-Za-z0-9_]*`。兩種 LiDAR 輸出共用同一座標框架。

將 `MJ_ROS_ARGS` 傳給模擬器。下列範例各自獨立。外掛用 `shlex.split` 處理引號，以第一個 `__ns` 解析相對名稱。每個鍵先套用最後一個 `-p`，再套用第一個符合的 `-r`。用 `__node` 或 `__name` 重新命名唯一的節點。核心主題可明確重新映射。重新映射 `/tf` 或 `/tf_static` 不會建立發布端。六個核心名稱即使未使用也會保留。最終主題重複時，外掛會指出兩個來源並停止啟動。

相機和 IMU 的覆寫值須為絕對主題。下例的影像覆寫也會將校正資訊移至 `/front/camera_info`。LiDAR 須加上 `.scan` 或 `.points`，單寫 `topics.robot_chassis` 無效。原始倉庫場景的 IMU 站點沒有 `framequat`，因此 `/robot_imu/data` 將姿態標為未知。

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

若模型有名為 `imu` 且通道齊全的 IMU，可用 `MJ_ROS_ARGS='--ros-args -p topics.imu:=/robot1/imu'`。

## 來源

遷移計畫與 MuJoCo 介面見 [SOURCE.md](../SOURCE.md)。
[ROS 介面差異](PARITY.md)說明本專案與 Isaac Sim 和 Gazebo 有哪些不同，以及保留這些差異的原因。

## 授權

[Apache-2.0](../LICENSE)
