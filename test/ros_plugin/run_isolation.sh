set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../docker/env.sh"

simulator="${1:?Pass the Jazzy test container started with --network host --ipc shareable}"
work="${2:?Pass the host directory mounted at /work}"
python="${3:?Pass the Python executable inside the simulator container}"
mujoco_checkout="${4:?Pass the MuJoCo source checkout inside the simulator container}"
shift 4
root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ "$(docker inspect --type container --format '{{.HostConfig.NetworkMode}} {{.HostConfig.IpcMode}}' "$simulator")" != "host shareable" ]]; then
    echo "Start $simulator with --network host --ipc shareable." >&2
    exit 1
fi

state="$(mktemp -d "$work/isolation.XXXXXXXX")"
name="mujoco-ros-io-2-peer-${state##*.}"
mounted="/work/${state##*/}"
simulation=
cleanup() {
    local status=$?
    if [[ -n "$simulation" ]]; then
        touch "$state/abort"
        wait "$simulation" || status=1
    fi
    if [[ -s "$state/peer.cid" ]]; then
        docker rm -f "$(<"$state/peer.cid")" >/dev/null || status=1
    fi
    rm -rf -- "$state" || status=1
    exit "$status"
}
trap cleanup EXIT

cp "$root/isolation.py" "$state"
docker run -d --cidfile "$state/peer.cid" "${docker_labels[@]}" --name "$name" --network host \
    --ipc "container:$simulator" -v "$state:/probe" ros:jazzy sleep 90
docker exec "$simulator" bash -ec '
    source /opt/ros/jazzy/setup.bash
    export PYTHONPATH="$3/framework:$3${PYTHONPATH:+:$PYTHONPATH}"
    exec "$1" \
        "$2/isolation.py" simulate "$2" --ros-args \
        -r /clock:=/mujoco_ros_io_isolation_test/clock \
        -r /joint_states:=/mujoco_ros_io_isolation_test/joint_states \
        -r /cmd_vel:=/mujoco_ros_io_isolation_test/cmd_vel
' bash "$python" "$mounted" "$mujoco_checkout" &
simulation=$!
docker exec -e ROS_DOMAIN_ID=0 -e ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET "$name" \
    bash -ec 'source /opt/ros/jazzy/setup.bash && python3 /probe/isolation.py isolated /probe'
if (( $# )); then
    "$@" < "$state/isolation.py"
fi
docker exec -e ROS_DOMAIN_ID=73 -e ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST "$name" \
    bash -ec 'source /opt/ros/jazzy/setup.bash && python3 /probe/isolation.py matched /probe'
wait "$simulation"
simulation=
