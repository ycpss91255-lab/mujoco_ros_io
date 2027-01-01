set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../docker/env.sh"
mode="${1:?Specify hook or main}"
image="${2:?Specify the ROS layer image}"
output="$(realpath -m "${3:?Specify a new evidence directory}")"
rate="${MJ_INTEGRATION_RATE:-20}"
remote="${4:-${MJ_INTEGRATION_REMOTE_HOST:-}}"
if [[ "$mode" == hook ]]; then
    : "${remote:?Specify a peer or set MJ_INTEGRATION_REMOTE_HOST}"
fi
ssh_options=(-o BatchMode=yes -o ConnectTimeout=10)
if [[ -n "${MJ_INTEGRATION_SSH_CONFIG:-}" ]]; then
    ssh_options+=(-F "$(realpath -e "$MJ_INTEGRATION_SSH_CONFIG")")
fi
cd "$(dirname "${BASH_SOURCE[0]}")"
observer=ros:jazzy
sim_user="$(bind_user)"
mkdir -m 770 "$output"
uptime >"$output/host-load-start.log"
common=("${docker_labels[@]}" -e HOME=/tmp
    --mount "type=bind,src=$PWD,dst=/probe,readonly")
evidence=(--mount "type=bind,src=$output,dst=/evidence")
matched=(-e ROS_DOMAIN_ID=73)
port="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')"
gpu=()
if [[ -d /dev/dri ]]; then
    gpu=(--device /dev/dri --group-add "$(stat -c %g /dev/dri/renderD128)")
fi
sim=
control=
start_sim() {
    local discovery=$1 directory=$2
    docker run -d --user "$sim_user" --init --network host "${common[@]}" "${matched[@]}" "${gpu[@]}" \
        --mount "type=bind,src=$directory,dst=/evidence" \
        -e MJ_INTEGRATION_VIDEO_MODE -e "ROS_AUTOMATIC_DISCOVERY_RANGE=$discovery" \
        -e "MJ_WS_RATE_HZ=$rate" -e "MJ_WS_PORT=$port" -e "MJ_INTEGRATION_MODE=$mode" \
        "$image" mj-up scene /opt/mujoco/example/warehouse_pushback.yaml --driver /probe/warehouse.py
}

stop_sim() {
    local id=$1 log=$2 result=0
    docker logs "$id" >"$log" 2>&1 || result=1
    docker rm -f "$id" >/dev/null || result=1
    return "$result"
}

cleanup() {
    local result=$?
    if [[ -n "$sim" ]]; then stop_sim "$sim" "$output/sim.log" || result=1; fi
    if [[ -n "$control" ]]; then stop_sim "$control" "$output/positive-control/sim.log" || result=1; fi
    exit "$result"
}
trap cleanup EXIT

source ./remote-probe.sh

sim="$(start_sim "" "$output")"
peer_user="$(peer_uid "$sim_user"):${sim_user#*:}"
peer=(--network host --user "$peer_user" "${localhost_profile[@]}")
printf '%s\n' "$port" >"$output/sim-port"
docker run --rm "${common[@]}" "${peer[@]}" "${evidence[@]}" "${matched[@]}" "$observer" \
    python3 /probe/observe.py "$mode" --output /evidence --minimum-fraction 0.9
uptime >"$output/host-load-after-measurement.log"
docker run --rm "${common[@]}" "${peer[@]}" "${evidence[@]}" "${matched[@]}" "$observer" bash /probe/topics.sh "$mode"

if [[ "$mode" == hook ]]; then
    docker run --rm "${common[@]}" "${peer[@]}" -e ROS_DOMAIN_ID=0 \
        "$observer" bash /probe/isolate.sh 0 >"$output/isolation-same-nuc.log"
    remote_probe 73 isolate "$output" "$output/isolation-other-nuc.log"
    remote_probe 0 isolate "$output" "$output/isolation-other-nuc-0.log"
    date +%s%N >"$output/isolated_until_ns"
    docker run --rm "${common[@]}" "${peer[@]}" "${evidence[@]}" "${matched[@]}" "$observer" \
        python3 /probe/commands.py drive /evidence
    sleep 2
    docker run --rm "${common[@]}" "${peer[@]}" "${evidence[@]}" "$observer" \
        python3 /probe/commands.py verify /evidence
    stop_sim "$sim" "$output/sim.log"
    sim=
    mkdir "$output/positive-control"
    control="$(start_sim SUBNET "$output/positive-control")"
    for ((attempt=0; attempt<60; attempt++)); do
        if [[ -s "$output/positive-control/controls.csv" ]]; then break; fi
        [[ "$(docker inspect -f '{{.State.Running}}' "$control")" == true ]]
        sleep 1
    done
    test -s "$output/positive-control/controls.csv"
    remote_probe 73 drive "$output/positive-control" "$output/positive-control/remote.log"
fi
