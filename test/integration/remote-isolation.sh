set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
docker run --rm --label owner=mujoco_ros_io-4 --network host \
    -e ROS_DOMAIN_ID=73 -e ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET \
    --mount "type=bind,src=$PWD,dst=/probe,readonly" ros:jazzy bash /probe/isolate.sh 73
