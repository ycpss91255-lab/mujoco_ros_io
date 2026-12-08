# mujoco_ros_io

[English](../README.md) · [繁體中文](README.zh-TW.md) · [简体中文](README.zh-CN.md)

MuJoCo シミュレーター向けの ROS 2 Jazzy I/O プラグインです。MuJoCo が
`MJ_IO_PLUGIN` を通じてプラグインを読み込み、プラグインは MuJoCo の
`OutputHub` からセンサーデータを受け取ります。ROS の依存関係はプラグインイメージに
含めるため、シミュレーターイメージには ROS が不要です。対象は ROS 2 のみです。

## 現在の状況

プラグインは開発中です。
[#2](https://github.com/ycpss91255-lab/mujoco_ros_io/issues/2) で実装、
[#3](https://github.com/ycpss91255-lab/mujoco_ros_io/issues/3) でイメージのビルド、
[#4](https://github.com/ycpss91255-lab/mujoco_ros_io/issues/4) で統合検証を追跡しています。

## 予定しているトピック仕様

| 方向 | トピックまたはデータストリーム | 用途 |
| --- | --- | --- |
| 配信 | `/clock` | シミュレーション時刻 |
| 配信 | `/joint_states` | 関節状態のフィードバック |
| 購読 | `/joint_command` | 各関節の駆動モードに応じて指令を解釈 |
| 配信 | カメラ画像、深度、LiDAR、IMU | シーンに含まれるセンサーのデータ |
| 購読 | `/cmd_vel` | シャーシがあるシーンでの速度指令 |

## 依存関係

- `MJ_IO_PLUGIN` と `OutputHub` を備えた MuJoCo シミュレーター
- プラグインイメージ内の ROS 2 Jazzy

**isaac_ros_io との違い。** トピック仕様は
[isaac_ros_io](https://github.com/ycpss91255-lab/isaac_ros_io) に準じます。
同プロジェクトは ROS 2 Humble を使用し、このプラグインは Jazzy を対象とします。

## 出典

移行計画と MuJoCo のインターフェースは [SOURCE.md](../SOURCE.md) を参照してください。

## ライセンス

[Apache-2.0](../LICENSE)
