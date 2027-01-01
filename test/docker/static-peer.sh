#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

image="${1:?runtime image}"
trials="${2:-1}"
[[ "$trials" =~ ^[1-9][0-9]*$ && "$trials" -le 200 ]]
common=("${docker_labels[@]}" -e HOME=/tmp -e ROS_DOMAIN_ID=73)
sim=
network="${PEER_NETWORK:-peer-$$}"
cleanup() {
    local result=$?
    if [[ -n "$sim" ]]; then
        docker logs "$sim" >&2
        docker rm -f "$sim" >/dev/null || result=1
    fi
    if [[ -z "${PEER_NETWORK:-}" ]]; then
        docker network rm "$network" >/dev/null || result=1
    fi
    exit "$result"
}
if [[ -z "${PEER_NETWORK:-}" ]]; then
    docker network create "${docker_labels[@]}" "$network" >/dev/null
fi
trap cleanup EXIT

status=0
error="$(docker run --rm "${common[@]}" -e ROS_STATIC_PEERS=external "$image" true 2>&1)" || status=$?
if [[ "$status" != 1 || "$error" != "ros_io error: ROS_STATIC_PEERS requires ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET" ]]; then
    printf 'Unexpected LOCALHOST startup result (%s): %s\n' "$status" "$error" >&2
    exit 1
fi

failed=0
run_case() {
    local mode=$1 location=$2 range=$3 discovery=$4 i
    local sim_net=$network peer_net=$network target expected=0
    local -a options=() peer=(-e ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET) client=(docker)
    if [[ "$mode" == host ]]; then
        sim_net=host
    fi
    if [[ "$range" == SUBNET ]]; then
        options+=(-e ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET)
        expected=$trials
    fi
    if [[ "$mode" == bridge && "$location" == shared ]]; then
        options+=(-e RESERVE_DISCOVERY_PORTS=1)
    fi
    sim="$(docker run -d --user 1000:1000 "${common[@]}" --network "$sim_net" "${options[@]}" \
        "$image" bash -ec '
            export PYTHONPATH="/opt/mujoco/framework:/opt/mujoco${PYTHONPATH:+:$PYTHONPATH}"
            exec "${MJ_PYTHON:-python3}" -c "$1"
        ' bash "$(cat test/docker/peer_sim.py)")"
    for ((i=0; i<60; i++)); do
        [[ "$(docker inspect -f '{{.State.Running}}' "$sim")" == true ]]
        if grep -qx ready <<< "$(docker logs "$sim")"; then break; fi
        sleep .25
    done
    (( i < 60 ))
    if [[ "$mode" == bridge && "$location" == shared ]]; then
        docker exec "$sim" sh -ec 'test "$ROS_AUTOMATIC_DISCOVERY_RANGE" = LOCALHOST && test -z "${FASTRTPS_DEFAULT_PROFILES_FILE:-}"'
        docker exec "$sim" /usr/local/lib/base/entrypoint.sh sh -ec '
            test "$ROS_AUTOMATIC_DISCOVERY_RANGE" = SYSTEM_DEFAULT && test -r "$FASTRTPS_DEFAULT_PROFILES_FILE"'
        docker exec -e ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET "$sim" /usr/local/lib/base/entrypoint.sh sh -ec '
            test "$ROS_AUTOMATIC_DISCOVERY_RANGE" = SUBNET && test -z "${FASTRTPS_DEFAULT_PROFILES_FILE:-}"'
        docker exec "$sim" bash -ic '
            test "$ROS_AUTOMATIC_DISCOVERY_RANGE" = SYSTEM_DEFAULT && test -r "$FASTRTPS_DEFAULT_PROFILES_FILE"'
        docker exec -e ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET "$sim" bash -ic '
            test "$ROS_AUTOMATIC_DISCOVERY_RANGE" = SUBNET && test -z "${FASTRTPS_DEFAULT_PROFILES_FILE:-}"'
    fi
    if [[ "$location" == shared ]]; then
        peer_net="container:$sim"
        if [[ "$mode" == host ]]; then peer_net=host; fi
        peer=("${localhost_profile[@]}")
        expected=$trials
    elif [[ "$location" == remote ]]; then
        client=(docker --context "$PEER_CONTEXT")
        peer_net=$sim_net
    fi
    if [[ "$mode" == host && "$location" == local && -n "${PEER_RETURN_ADDRESS:-}" ]]; then
        peer+=(--ip "$PEER_RETURN_ADDRESS" -e "PEER_RETURN_ADDRESS=$PEER_RETURN_ADDRESS"
            -p "$PEER_RETURN_ADDRESS:25662-25663:25662-25663/udp")
    fi
    if [[ "$discovery" == static ]]; then
        if [[ "$mode" == bridge ]]; then
            target="$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$sim")"
        elif [[ "$location" == remote ]]; then
            target="${PEER_HOST_ADDRESS:?}"
        else
            target="${PEER_HOST_ADDRESS:-$(hostname -I | cut -d' ' -f1)}"
        fi
        peer+=(-e "ROS_STATIC_PEERS=$target")
    fi
    local log clock imu moved sim_log
    log="$("${client[@]}" run --rm -i --user 1002:1002 "${common[@]}" --network "$peer_net" "${peer[@]}" \
        ros:jazzy bash -ec 'cat >/tmp/peer.py; for ((i=1;i<=$1;i++)); do python3 /tmp/peer.py "$i"; done' \
        bash "$trials" < test/docker/peer.py)"
    read -r clock imu < <(awk -v trials="$trials" '
        /^received [01] [01]$/ {n++; c+=$2; i+=$3}
        END {if (n==trials) print c,i}
    ' <<< "$log")
    [[ "$(docker inspect -f '{{.State.Running}}' "$sim")" == true ]]
    sim_log="$(docker logs "$sim")"
    moved="$(awk -v trials="$trials" '
        /^moved / {
            if ($2 < 1 || $2 > trials || seen[$2]++) exit 1
            n++
        }
        END {print n+0}
    ' <<< "$sim_log")"
    docker rm -f "$sim" >/dev/null
    sim=
    echo "$mode $location $range $discovery clock=$clock/$trials imu=$imu/$trials moved=$moved/$trials"
    if (( clock != expected || imu != expected || moved != expected )); then
        echo "Assertion failed: expected $expected/$trials for each" >&2
        failed=1
    fi
}

case "${3:-local}" in
    local|local-bridge)
        modes=(bridge)
        if [[ "${3:-local}" == local ]]; then modes+=(host); fi
        for mode in "${modes[@]}"; do
            run_case "$mode" local LOCALHOST auto
            run_case "$mode" local LOCALHOST static
            run_case "$mode" local SUBNET static
            run_case "$mode" shared LOCALHOST auto
        done
        run_case bridge local SUBNET auto
        ;;
    bridge|host)
        run_case "$3" remote LOCALHOST static
        run_case "$3" remote SUBNET static
        ;;
    *) exit 2 ;;
esac
exit "$failed"
