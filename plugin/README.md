# MuJoCo ROS 2 Jazzy 插件

以 `MJ_IO_PLUGIN=mujoco_ros_io:setup` 啟用。啟動時，插件會對未設定的環境變數使用 `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` 和 `ROS_DOMAIN_ID=73`，並記錄生效的設定。通訊端需使用相同的 domain；預設探索限於本機。若要使用一般子網路探索，可在啟動模擬器前設定 `ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET ROS_DOMAIN_ID=0`。

這兩個預設值會寫入整個 Python 程序的環境。之後在同一程序初始化的 rclpy 或其他 ROS context 也會讀到這些值。調整設定時，請先設定環境變數，再啟動模擬器。

倉庫底盤每步依 `/cmd_vel` 更新輪速。啟動時尚未收到指令，或指令已達 0.5 秒模擬時間的逾時，兩輪控制值會寫為零。同一步收到的輪子 `/joint_command` 優先套用。下一步會再次依 `/cmd_vel` 更新輪速。
