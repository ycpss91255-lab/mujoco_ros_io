#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."

pinned_image="$(sed -n 's/^ARG MUJOCO_IMAGE=//p' Dockerfile)"
if [[ ! "$pinned_image" =~ ^localhost/mujoco-stream:[0-9a-f]{40}$ ]]; then
    printf 'Expected a MuJoCo SHA in the default base image tag, got %s\n' "$pinned_image" >&2
    exit 1
fi

work="$(mktemp -d)"
run="mujoco-ros-io-${work##*.}"
run="${run,,}"
base="mujoco-stream:$run"
plain="mujoco-noble:$run"
layer="mujoco-ros-io:$run"
plain_layer="mujoco-ros-io:$run-noble"
observer=ros:jazzy
labels=()
if [[ -n "${DOCKER_OWNER:-}" ]]; then
    labels=(--label "owner=$DOCKER_OWNER")
fi
test_tools="$(bash .base/script/ci/testtools_image.sh .base)"
build_args=(--build-arg "TEST_TOOLS_IMAGE=$test_tools")
sim=
images=()

cleanup() {
    local result=$?
    if [[ -n "$sim" ]]; then
        docker logs "$sim" || result=1
        docker rm -f "$sim" >/dev/null || result=1
    fi
    if (( ${#images[@]} )); then
        docker image rm "${images[@]}" >/dev/null || result=1
    fi
    rm -rf -- "$work"
    exit "$result"
}
trap cleanup EXIT

bash script/build-mujoco-base.sh "$base"
images+=("$base")
revision="$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$base")"
if [[ "localhost/mujoco-stream:$revision" != "$pinned_image" ]]; then
    printf 'Expected MuJoCo base %s, got revision %s\n' "$pinned_image" "$revision" >&2
    exit 1
fi
docker build "${labels[@]}" "${build_args[@]}" --build-arg "MUJOCO_IMAGE=$base" --target runtime -t "$layer" .
images=("$layer" "${images[@]}")

docker build "${labels[@]}" -t "$plain" - <<'DOCKERFILE'
FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates libgl1 libglfw3 python3-venv \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 1001 user \
    && python3 -m venv /opt/mujoco-venv \
    && /opt/mujoco-venv/bin/pip install --no-cache-dir mujoco==3.12.0
ENV MJ_PYTHON=/opt/mujoco-venv/bin/python
USER user
DOCKERFILE
images=("$plain" "${images[@]}")
docker build "${labels[@]}" "${build_args[@]}" --build-arg "MUJOCO_IMAGE=$plain" \
    --build-arg MUJOCO_USER=1001:1001 --target runtime -t "$plain_layer" .
images=("$plain_layer" "${images[@]}")

for image in "$layer" "$plain_layer"; do
    echo "Checking linked libraries and isolation for $image"
    docker run --rm -i "${labels[@]}" -e ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET \
        "$image" bash -s < test/docker/image.sh
    docker run --rm -i "${labels[@]}" -e MJ_ROS_DISCOVERY_RANGE=SUBNET \
        "$image" bash -s < test/docker/image.sh
done

docker pull "$observer"
model_args=()
sim_user=1000:1000
if [[ -n "${MJ_SMOKE_MODEL:-}" ]]; then
    test -f "$MJ_SMOKE_MODEL"
    sim_user="$(id -u):$(id -g)"
    model_dir="$(cd "$(dirname "$MJ_SMOKE_MODEL")" && pwd)"
    model_args=(--mount "type=bind,src=$model_dir,dst=/tmp/smoke-model,readonly"
        -e "MJ_MODEL=/tmp/smoke-model/${MJ_SMOKE_MODEL##*/}")
fi
sim="$(docker run -d "${labels[@]}" --ipc shareable --user "$sim_user" -e HOME=/tmp "${model_args[@]}" \
    "$layer" mj-up headless --steps "${MJ_SMOKE_STEPS:-15000}")"
docker run --rm -i "${labels[@]}" --network "container:$sim" --ipc "container:$sim" \
    --user "$sim_user" -e HOME=/tmp -e ROS_DOMAIN_ID=73 -e ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
    "$observer" bash -es <<'BASH'
set -o pipefail
for topic in /clock /joint_states; do
    echo "Observing $topic"
    case "$topic" in
        /clock) message_type=rosgraph_msgs/msg/Clock; field=clock ;;
        /joint_states) message_type=sensor_msgs/msg/JointState; field=position ;;
    esac
    message="$(timeout 8s ros2 topic echo --once "$topic" "$message_type")"
    printf '%s\n' "$message"
    grep -q "^${field}:" <<< "$message"
    status=0
    rates="$(timeout 5s env PYTHONUNBUFFERED=1 ros2 topic hz --window 10 "$topic")" || status=$?
    [[ "$status" == 124 ]]
    printf '%s\n' "$rates"
    grep -Eq 'average rate: [1-9][0-9]*' <<< "$rates"
done
BASH
test "$(timeout 90s docker wait "$sim")" = 0
