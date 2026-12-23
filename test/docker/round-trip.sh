#!/usr/bin/env bash
set -euo pipefail

sim_user="$1"
shift
labels=()
if [[ -n "${DOCKER_OWNER:-}" ]]; then
    labels=(--label ws=gazebo_ws --label "owner=$DOCKER_OWNER")
fi
sim="$(docker run -d "${labels[@]}" --ipc shareable --user "$sim_user" -e HOME=/tmp "$@")"

cleanup() {
    local result=$?
    docker logs "$sim" || result=1
    docker rm -f "$sim" >/dev/null || result=1
    exit "$result"
}
trap cleanup EXIT

docker run --rm -i "${labels[@]}" --network "container:$sim" --ipc "container:$sim" \
    --user "$sim_user" -e HOME=/tmp -e ROS_DOMAIN_ID=73 -e ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
    ros:jazzy bash -es <<'BASH'
set -o pipefail
for topic in /clock /joint_states; do
    echo "Observing $topic"
    case "$topic" in
        /clock) message_type=rosgraph_msgs/msg/Clock; field=clock ;;
        /joint_states) message_type=sensor_msgs/msg/JointState; field=position ;;
    esac
    if ! message="$(timeout 8s ros2 topic echo --once "$topic" "$message_type")"; then
        echo "Failed to receive $topic from the simulator" >&2
        exit 1
    fi
    printf '%s\n' "$message"
    grep -q "^${field}:" <<< "$message"
    status=0
    rates="$(timeout 5s env PYTHONUNBUFFERED=1 ros2 topic hz --window 10 "$topic")" || status=$?
    printf '%s\n' "$rates"
    if [[ "$status" != 124 ]] || ! awk '/average rate:/ && $3 + 0 >= 1 { seen = 1 } END { exit !seen }' <<< "$rates"; then
        echo "Expected at least 1 Hz on $topic (ros2 topic hz status: $status)" >&2
        exit 1
    fi
done
BASH
if ! status="$(timeout 90s docker wait "$sim")" || [[ "$status" != 0 ]]; then
    echo "Simulator did not exit successfully (exit status: ${status:-unavailable})" >&2
    exit 1
fi
