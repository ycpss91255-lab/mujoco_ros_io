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

if [[ "$ROS_AUTOMATIC_DISCOVERY_RANGE" == LOCALHOST && -z "${FASTRTPS_DEFAULT_PROFILES_FILE:-}" ]]; then
    export FASTRTPS_DEFAULT_PROFILES_FILE=/etc/mujoco_ros_io/fastdds-localhost.xml
    if [[ "${RMW_IMPLEMENTATION:-rmw_fastrtps_cpp}" == rmw_fastrtps_cpp ]]; then
        export ROS_AUTOMATIC_DISCOVERY_RANGE=SYSTEM_DEFAULT
        unset MJ_ROS_DISCOVERY_RANGE
        echo "LOCALHOST isolation enforced by fastdds-localhost.xml; ROS_AUTOMATIC_DISCOVERY_RANGE set to SYSTEM_DEFAULT, ROS_STATIC_PEERS ignored" >&2
    fi
fi
