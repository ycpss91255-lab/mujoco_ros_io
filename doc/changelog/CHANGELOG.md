# Changelog

## [Unreleased]

### Changed

- Pin the runtime and CI source checkout to MuJoCo v0.1.0-rc4 at `bf74085cf0b17e3190d15b82fee1eae9b69b6ec3` (#48).
- Test the original warehouse IMU without injecting a frame quaternion. Both mjviz listeners now default to IPv4 loopback (#48).
- Publish `/clock` and `/joint_states` after every physics step in streaming and headless modes. Catch-up bursts can overflow shallow subscriber queues even with `RELIABLE`. Increase the subscription history depth if you need every step. Sensor output stays on the OutputHub schedule (#36).

## [v0.1.0-rc3]

### Changed

- Pin the MuJoCo v0.1.0-rc2 image and plugin test source to revision `68c877d062372f05fe046d754aedcdf631ffd7bf` (#17).
- Propagate the warehouse driver's preparation result so rc2 starts the simulation and reports configuration errors (#17).

## [v0.1.0-rc2]

### Changed

- Pin the published MuJoCo v0.1.0-rc1 image by digest and record both its revision and image reference in release notes and image metadata (#15).
- Verify all seven warehouse sensor topics through register_output alongside clock and joint states in Docker smoke tests (#15).

## [v0.1.0-rc1]

### Added

- Set up the project, CI checks and merge queue verification (#5).
- Add the Rust ROS 2 Jazzy plugin for MuJoCo, including joint commands, wheel controls and local discovery by default (#6).
- Test wheel direction and control range clamping on the warehouse robot (#8).
- Package the plugin as a runtime layer on a pinned MuJoCo stream image (#9).
- Verify ROS topic delivery on both the pinned stream image and an Ubuntu Noble base without ROS preinstalled (#11).
- Verify OutputHub topics, controls and video during ROS-driven simulation on NUCs (#12).
