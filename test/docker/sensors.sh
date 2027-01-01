#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
common=("${docker_labels[@]}" -e HOME=/tmp
    --mount "type=bind,src=$PWD/test/integration,dst=/probe,readonly"
    --mount "type=bind,src=$2,dst=/evidence")
sim="$(docker run -d --init --user 1000:1000 "${common[@]}" -e MJ_WS_RATE_HZ=5 \
    -e MJ_INTEGRATION_MODE=smoke "$1" mj-up scene /opt/mujoco/example/warehouse_pushback.yaml \
    --driver /probe/warehouse.py)"
cleanup() {
    local result=$?
    docker logs "$sim" || result=1
    docker rm -f "$sim" >/dev/null || result=1
    exit "$result"
}
trap cleanup EXIT
peer=("${common[@]}" --network "container:$sim" --user 1002:1002 "${localhost_profile[@]}")
docker run --rm "${peer[@]}" -e ROS_DOMAIN_ID=73 ros:jazzy \
    python3 /probe/observe.py hook --output /evidence --seconds 5 --minimum-fraction 0.2
docker run --rm "${peer[@]}" -e ROS_DOMAIN_ID=74 ros:jazzy python3 /probe/observe.py isolate --domain 74
[[ "$(docker inspect -f '{{.State.Running}}' "$sim")" == true ]]
