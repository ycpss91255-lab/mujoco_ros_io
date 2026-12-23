#!/usr/bin/env bash
set -euo pipefail
labels=(--label ws=gazebo_ws --label "owner=${DOCKER_OWNER:-mujoco_ros_io-17}")
common=("${labels[@]}" --user 1000:1000 -e HOME=/tmp
    --mount "type=bind,src=$PWD/test/integration,dst=/probe,readonly"
    --mount "type=bind,src=$2,dst=/evidence")
sim="$(docker run -d --init --ipc shareable "${common[@]}" -e MJ_WS_RATE_HZ=5 \
    -e MJ_INTEGRATION_MODE=smoke "$1" mj-up scene /opt/mujoco/example/warehouse_pushback.yaml \
    --driver /probe/warehouse.py)"
cleanup() {
    local result=$?
    docker logs "$sim" || result=1
    docker rm -f "$sim" >/dev/null || result=1
    exit "$result"
}
trap cleanup EXIT
docker run --rm "${common[@]}" --network "container:$sim" --ipc "container:$sim" \
    -e ROS_DOMAIN_ID=73 -e ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST ros:jazzy \
    python3 /probe/observe.py hook --output /evidence --seconds 5 --minimum-fraction 0.2
