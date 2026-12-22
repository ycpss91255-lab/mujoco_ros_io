# Changelog

## [Unreleased]

## [v0.1.0-rc1]

### Added

- Set up the project, CI checks and merge queue verification (#5).
- Add the Rust ROS 2 Jazzy plugin for MuJoCo, including joint commands, wheel controls and local discovery by default (#6).
- Test wheel direction and control range clamping on the warehouse robot (#8).
- Package the plugin as a runtime layer on a pinned MuJoCo stream image (#9).
- Verify ROS topic delivery on both the pinned stream image and an Ubuntu Noble base without ROS preinstalled (#11).
- Verify OutputHub topics, controls and video during ROS-driven simulation on NUCs (#12).
