#!/usr/bin/env bash
set +u
if [[ -r /mujoco-entrypoint.sh ]]; then
    source /mujoco-entrypoint.sh
fi
set +u
source /opt/ros/jazzy/setup.bash --
set -u

export ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-73}"
discovery_range="${ROS_AUTOMATIC_DISCOVERY_RANGE:-LOCALHOST}"
if [[ "$discovery_range" == SUBNET ]]; then
    discovery_range=LOCALHOST
fi
export ROS_AUTOMATIC_DISCOVERY_RANGE="${MJ_ROS_DISCOVERY_RANGE:-$discovery_range}"
unset discovery_range
