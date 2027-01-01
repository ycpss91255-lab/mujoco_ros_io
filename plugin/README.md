# MuJoCo ROS 2 Jazzy 插件

以 `MJ_IO_PLUGIN=mujoco_ros_io:setup` 啟用。插件預設使用 `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` 與 `ROS_DOMAIN_ID=0`，容器進入點會記錄生效值。預設通訊端也要在同一主機、使用 domain 0。

插件會保留非空的 `ROS_AUTOMATIC_DISCOVERY_RANGE`。在容器外直接使用插件時，若先載入 Jazzy 的 `setup.bash`，未設定的探索範圍會變成 `SUBNET`。這個預設值來自 `ros-jazzy-ros-environment` 4.2.1 的 `/opt/ros/jazzy/share/ros_environment/environment/1.ros_discovery.dsv` 第 1 行 `set-if-unset;ROS_AUTOMATIC_DISCOVERY_RANGE;SUBNET`。

若要限制在本機探索，請在 `source /opt/ros/jazzy/setup.bash` 前執行 `export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`，或交由映像進入點處理。進入點會在載入 Jazzy 前保存設定，預設使用 `LOCALHOST`。若要使用網域 0 與子網探索，設定 `ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET ROS_DOMAIN_ID=0`。

插件在初始化 ROS context 前更新整個 Python 程序的環境。之後在同一程序內初始化的 rclpy 或其他 ROS context 也會讀到這些值。請在啟動模擬器前完成設定。顯式設定的 ROS 靜態探索同儕及 DDS 設定也會影響探索範圍。

使用 `bash test/ros_plugin/run_isolation.sh SIMULATOR WORK PYTHON MUJOCO_CHECKOUT` 驗證 Jazzy 正常啟動環境。測試可再接一個遠端執行命令，透過標準輸入傳入 Python 探針。該命令須在另一台主機的 `ros:jazzy` 容器以 host network 啟動，source Jazzy 環境、配合此測試固定設定 domain 73，再執行 `python3 - remote`。

倉庫底盤每步依 `/cmd_vel` 更新輪速。啟動時尚未收到指令，或指令已達 0.5 秒模擬時間的逾時，兩輪控制值會寫為零。同一步收到的輪子 `/joint_command` 優先套用。下一步會再次依 `/cmd_vel` 更新輪速。

串流與 headless 都由 MuJoCo 在每次 `mj_step` 前呼叫 `get_joint_commands()`。插件依致動器索引合併兩個主題的指令，每個目標只寫入一次，並回傳空字典，讓 MuJoCo 略過後續換算。底盤沿用插件的辨識方式，無須設定 `robot.chassis`。每次物理步結束後，MuJoCo v0.1.0-rc3 透過 `publish_step(model, data)` 發布 `/clock` 和 `/joint_states`。感測器由 `OutputHub` 排程。`publish()` 會檢查主機是否已取得 `publish_step`。

這些指令使用致動器的控制值。插件支援符合增益條件的濾波位置驅動，且不依齒輪比再次縮放控制值。MuJoCo 的關節與模式對應表無法區分同一關節上同模式的不同致動器，也不涵蓋濾波位置驅動。
