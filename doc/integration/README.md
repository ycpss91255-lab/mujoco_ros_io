# MuJoCo ROS 2 NUC 整合驗證

使用 `stream` 基底建置本 repo 的 `runtime`。MuJoCo PR #71 使用
`12c873a11ed977dadc3631a9b3fed212a50c16f0`。對照組使用 MuJoCo `main`
的 `a3c40736b39ede87af7cc1e58269ef5dce024078`。在 NUC 的測試目錄將各版本
checkout 到 `MUJOCO_CHECKOUT`，並分別以 `hook` 及 `main` 作為 `VARIANT` 執行。

```bash
source test/docker/env.sh
TEST_TOOLS_IMAGE=ghcr.io/ycpss91255-lab/test-tools:v0.43.0-rc9
docker_build --target stream \
  --label "org.opencontainers.image.revision=$(git -C "$MUJOCO_CHECKOUT" rev-parse HEAD)" \
  --build-arg "TEST_TOOLS_IMAGE=$TEST_TOOLS_IMAGE" \
  -t "mujoco-stream:$VARIANT" "$MUJOCO_CHECKOUT"
docker_build --target runtime \
  --build-arg "TEST_TOOLS_IMAGE=$TEST_TOOLS_IMAGE" \
  --build-arg "MUJOCO_IMAGE=mujoco-stream:$VARIANT" -t "mujoco-ros-io:$VARIANT" .
```

在模擬所在 NUC 執行。hook 必須指定第四個參數或設定 `MJ_INTEGRATION_REMOTE_HOST`。
main 不執行跨機探針。各端可用 `MUJOCO_ROS_IO_DOCKER_LABELS` 提供以空白分隔的
`key=value` 清單，預設不加標籤。run.sh 會將標籤轉送到 peer。分別登入時需在兩端各自設定。
跨機探針需要從該 NUC 以非互動 SSH 連到第二台 NUC，且
第二台需能執行 Docker。在兩台 NUC 之間登入時使用 `ssh -A` 轉送已載入金鑰的
SSH agent，或在模擬所在 NUC 設定可直接登入第二台的金鑰。若模擬所在 NUC 無法
解析第二台的 SSH 別名，請使用可解析的目標作為第四個參數，或以
`MJ_INTEGRATION_SSH_CONFIG` 指定包含別名與 HostName 的 SSH 設定。建議先從
模擬所在 NUC 執行 `ssh -F "$MJ_INTEGRATION_SSH_CONFIG" -o BatchMode=yes cyc-nuc-002 hostname`
（使用預設 SSH 設定時省略 `-F`）。遠端只需 Bash 與 Docker。單獨執行探針時，
可在第二台的 checkout 執行 `bash test/integration/remote-isolation.sh`。

```bash
just integration run hook mujoco-ros-io:hook evidence-hook cyc-nuc-002
just integration run main mujoco-ros-io:main evidence-main
MJ_INTEGRATION_RATE=60 just integration run hook mujoco-ros-io:hook evidence-hook-60 cyc-nuc-002
just integration plot mujoco-ros-io:hook evidence-hook
```

出圖容器會安裝指定版本的 Matplotlib。每個 topic 的接收與發佈平均頻率門檻為目標值的 90%，
預設為 18 Hz，60 Hz 測試的門檻為 54 Hz。目標頻率由模擬的 stream 設定讀取。60 Hz 是額外的容量測試，深度影像可能因主機負載而低於門檻。
此版本的 stream 每次發佈都呼叫一次 OutputHub，所有已註冊感測器共用此排程。頻率圖
使用完整一秒內的 DDS source timestamp 計數。延遲是 DDS source timestamp 至同機
ROS 訂閱回呼的 wall time。模擬時間偏差是訊息 header stamp 減去最近收到的 `/clock`。在 MuJoCo #71，
同一輪 `publish_io` 先發佈感測器，接著發佈時鐘。若感測器回呼先收到訊息，
最近的時鐘仍可能來自上一輪，因此偏差可接近一個 stream 週期。

煙霧測試直接載入原始 warehouse 場景。控制測試只在暫存副本中新增三個測試用 actuator。
原始 IMU 沒有 framequat，測試會檢查 `/robot_imu/data` 的姿態四元數全為零且 `orientation_covariance[0]` 為 `-1`。
控制檢查讀取 `data.ctrl`、輪速及托盤位置。模擬器與同機探針共用 host network，
各自使用獨立 IPC、不同 UID，並載入相同的 loopback UDPv4 設定檔。
測試將模擬器網域固定為 73（一般預設為 0）。同機 domain 0/LOCALHOST 及另一台 NUC 的 domain 73、0/SUBNET 探針都要成功隔離。
跨機探針列出 topic，連續五秒傳送 `/cmd_vel`，檢查模擬器的發佈者和命令訂閱者。
每次探測期間，模擬時間必須前進，左右輪控制值須為零，輪速絕對值須小於 0.01 rad/s。
另起 `ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET` 模擬器做正向對照，domain 73 探針必須看到
`/clock`、`/joint_states` 並匹配 `/cmd_vel`，且兩輪須同時收到控制並超過 1 rad/s。
紀錄存於 `isolation-other-nuc.log`、`isolation-other-nuc-0.log` 和 `positive-control/remote.log`。

## 兩台 NUC 無法互相登入時

從工作站分別登入兩端，在相同版本的 checkout 執行以下步驟。只驗證隔離時，
可直接用已發布的映像，無須建置或量測頻率。在模擬端（例如 cyc-nuc-001）
將 `IMAGE` 設為待驗證的映像 digest，先用空的 `discovery` 陣列啟動。
此處使用 rootless Docker，保留映像預設使用者。只在私人工作目錄中開放新建的證據目錄供容器寫入。

```bash
source test/docker/env.sh
discovery=()
out=$(mktemp -d "$PWD/run.XXXXXX")
chmod 777 "$out"
id=$(docker run -d --init -e ROS_DOMAIN_ID=73 "${docker_labels[@]}" --network host \
  -v "$PWD/test/integration:/probe:ro" \
  -v "$out:/evidence" -e MJ_INTEGRATION_MODE=hook -e MJ_INTEGRATION_VIDEO_MODE=viewer-only \
  -e MJ_WS_RATE_HZ=10 -e MJ_WS_PORT=35930 "${discovery[@]}" "$IMAGE" mj-up scene \
  /opt/mujoco/example/warehouse_pushback.yaml --driver /probe/warehouse.py)
```

待 `controls.csv` 持續增加後，每次探測前在模擬端執行
`offset=$(( $(wc -l < "$out/controls.csv") - 1 ))`。在 peer（例如 cyc-nuc-002）
依序執行下列兩個指令，每次結束後都回到模擬端執行
`python3 test/integration/wheels.py isolate "$out/controls.csv" "$offset"`。
探針預設用 `ros:jazzy`，可用 `MJ_INTEGRATION_PEER_IMAGE` 指定含 ROS CLI 及 rclpy 的映像 digest。

```bash
bash test/integration/remote-isolation.sh 73 isolate
bash test/integration/remote-isolation.sh 0 isolate
```

用 `docker rm -f "$id"` 停止預設模擬器，改用 `discovery=(-e ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET)` 和新的證據目錄重啟。
重新取得 offset，在 peer 執行 `bash test/integration/remote-isolation.sh 73 drive`，
回模擬端執行 `python3 test/integration/wheels.py drive "$out/controls.csv" "$offset"` 後停止模擬器。

## 錄影

```bash
just integration video mujoco-ros-io:hook evidence-video
just integration video mujoco-ros-io:hook evidence-viewer-only viewer-only
```

預設錄影啟用所有感測器。`viewer-only` 停用 RGB 和深度的離屏渲染，保留 ROS 操控、
LiDAR 和 IMU，用於量測相機讀取成本對串流的影響。兩種模式都以 320×240 viewport
及預設 100 Hz WebSocket 更新目標執行。錄影保留原始 WebM，並在該檔案上執行 ffprobe
和 mpdecimate。每秒統計包含來源 canvas 雜湊、WebM 解碼影格數及 mpdecimate 保留
影格數。控制日誌用於對齊行駛區間並檢查模擬時間與牆鐘時間比例。ROS 先向前推動托盤，
接著倒車，避免持續頂住場景邊界。錄影必須涵蓋輪控開始前及結束後，
至少包含七個完整的受控秒。每個受控秒均需達 55 張相異 canvas 影格、
55 張 WebM 影格及 55 張 mpdecimate 保留影格。輪控與托盤位移分別檢查。
`video-metrics.json` 也會列出起步、命令結束及錄影起訖的部分秒。

可透過 `MJ_VIDEO_SIM_RENDER_NODE` 和 `MJ_VIDEO_VIEWER_RENDER_NODE` 將模擬與瀏覽器
指定到不同 GPU 的 render node。雙 GPU 的 NUC 上可設定
`MJ_VIDEO_VIEWER_RENDER_NODE=/dev/dri/renderD129`，MuJoCo 使用預設的
`/dev/dri/renderD128`。錄影容器安裝 Mesa 驅動並啟用 Chromium ANGLE EGL。
`browser-gpu.json` 保存實際 renderer，軟體渲染會使驗證失敗。

![20 Hz 設定下每秒收到的 DDS 發佈數](nuc-integration-rate.png)

![20 Hz 設定下的訂閱延遲](nuc-integration-latency.png)

## Fast DDS static peer 隔離

在專用的 ROS domain 73 執行 `bash test/docker/static-peer.sh <runtime-image> 10`。
每輪重啟 peer，訂閱 `/clock` 和 `/imu/data`，並以不同速度送出 `/cmd_vel`。
模擬端直接檢查兩輪控制值和關節速度。此指令涵蓋 bridge 與 host。
模擬端在預設 `LOCALHOST` 下若指定非空的 `ROS_STATIC_PEERS`，必須在啟動前失敗。
矩陣的 static 欄則只在外部探針指定模擬端位址。預設隔離時探針應無法收發，
模擬端明確設定 `ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET` 時應能收發並帶動兩輪。
一般 `bash test/docker/smoke.sh` 只跑 bridge 同機矩陣，每格一次。
CI 使用 `MJ_SMOKE_HOST_PEERS=1 bash test/docker/smoke.sh`，同時驗證兩種模式。
請確定網域中沒有其他機器人或控制器。

- 同機 host 測試預設使用 `hostname -I` 的第一個位址，可用 `PEER_HOST_ADDRESS` 指定。
  若 rootless Docker 需要回程轉送，將 `PEER_NETWORK` 設為預先建立的測試 bridge，
  `PEER_RETURN_ADDRESS` 設為主機上另一個可供該 bridge 分配的本機位址。
  Peer 保留 UDP 25660，讓 Fast DDS 使用下一組 participant 連接埠 25662、25663，
  並將這兩個 UDP 連接埠發布至該位址。
- 跨主機時，將 `PEER_CONTEXT` 設為第二台主機的 Docker context。
  使用第三個參數 `host` 時，需指定模擬主機的 `PEER_HOST_ADDRESS`。
  使用 `bridge` 時，兩台主機需有同名的 `PEER_NETWORK`，且兩端容器公布的位址
  必須能雙向傳送 DDS 單播封包。一般 Docker bridge 需另設路由或轉送。
  兩種模式都要求 SUBNET 對照完整通過，避免把網路不通誤判為隔離成功。

### Rootless Docker 同機 host 測試

使用 slirp4netns 時，僅指定 bridge gateway 無法讓模擬端回傳 DDS 封包。
先以 `ip -br -4 addr` 確認兩個主機位址。第一個是模擬端可達的主機位址，
第二個是主機已持有的備用位址（例如閒置的 bridge 介面），其所在的 /24
須可供 rootless Docker 建立獨立網路，且末碼不可為 0、254、255。
確認備用位址的 UDP 25662、25663 可發布。沒有合適位址時可直接跑預設 smoke。

在儲存庫根目錄執行下列指令，依提示輸入兩個位址。若需資源標籤，先匯出
`MUJOCO_ROS_IO_DOCKER_LABELS`。測試會自動發布回程埠，結束後移除測試網路。

```bash
(
    set -euo pipefail
    source test/docker/env.sh
    read -rp '模擬端主機位址: ' PEER_HOST_ADDRESS
    read -rp '備用回程位址: ' PEER_RETURN_ADDRESS
    export PEER_HOST_ADDRESS PEER_RETURN_ADDRESS
    export PEER_NETWORK="peer-host-$$"
    prefix=${PEER_RETURN_ADDRESS%.*}
    docker network create "${docker_labels[@]}" --subnet "$prefix.0/24" \
        --gateway "$prefix.254" "$PEER_NETWORK"
    trap 'docker network rm "$PEER_NETWORK"' EXIT
    MJ_SMOKE_HOST_PEERS=1 bash test/docker/smoke.sh
)
```

如需每格十次，將上方 smoke 指令換成 `bash test/docker/static-peer.sh <runtime-image> 10`，
並將 `<runtime-image>` 換成已建置的映像名稱。
