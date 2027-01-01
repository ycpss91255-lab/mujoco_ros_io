#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
cd "$(dirname "${BASH_SOURCE[0]}")/../.."

bash script/verify-mujoco-base.sh

work="$(mktemp -d)"
run="mujoco-ros-io-${work##*.}"
run="${run,,}"
plain="${docker_prefix:+$docker_prefix-noble}"
plain="${plain:-mujoco-noble}:$run"
layer="${docker_prefix:-mujoco-ros-io}:$run"
plain_layer="$layer-noble"
test_tools="$(bash .base/script/ci/testtools_image.sh .base)"
build_args=(--build-arg "TEST_TOOLS_IMAGE=$test_tools")
images=()

cleanup() {
    local result=$?
    if (( ${#images[@]} )); then
        docker image rm "${images[@]}" >/dev/null || result=1
    fi
    rm -rf -- "$work"
    exit "$result"
}
trap cleanup EXIT

docker_build "${build_args[@]}" --target runtime -t "$layer" .
images=("$layer" "${images[@]}")

docker_build "${build_args[@]}" --target smoke-noble -t "$plain" .
images=("$plain" "${images[@]}")
plain_base="$plain"
if [[ -n "$docker_builder" ]]; then
    plain_base=smoke-noble
fi
docker_build "${build_args[@]}" --build-arg "MUJOCO_IMAGE=$plain_base" \
    --build-arg MUJOCO_USER=1001:1001 --target runtime -t "$plain_layer" .
images=("$plain_layer" "${images[@]}")

for image in "$layer" "$plain_layer"; do
    echo "Checking linked libraries and isolation for $image"
    docker run --rm -i "${docker_labels[@]}" -e ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET -e EXPECTED_RANGE=SUBNET \
        "$image" bash -s < test/docker/image.sh
    docker run --rm -i "${docker_labels[@]}" -e FASTRTPS_DEFAULT_PROFILES_FILE= \
        "$image" bash -s < test/docker/image.sh
    docker run --rm -i "${docker_labels[@]}" -e ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
        "$image" bash -s < test/docker/image.sh
    docker run --rm -i "${docker_labels[@]}" -e FASTRTPS_DEFAULT_PROFILES_FILE=/custom.xml \
        -v "$profile_dir/fastdds-localhost.xml:/custom.xml:ro" \
        -e EXPECTED_PROFILE=/custom.xml "$image" bash -s < test/docker/image.sh
done

docker pull ros:jazzy
case "${MJ_SMOKE_HOST_PEERS:-0}" in
    0) bash test/docker/static-peer.sh "$layer" 1 local-bridge ;;
    1) bash test/docker/static-peer.sh "$layer" 1 local ;;
    *) echo "MJ_SMOKE_HOST_PEERS must be 0 or 1" >&2; exit 2 ;;
esac
mkdir -m 777 "$work/sensors"
bash test/docker/sensors.sh "$layer" "$work/sensors"
model_args=()
sim_user=1000:1000
if [[ -n "${MJ_SMOKE_MODEL:-}" ]]; then
    test -f "$MJ_SMOKE_MODEL"
    sim_user="$(id -u):$(id -g)"
    model_dir="$(cd "$(dirname "$MJ_SMOKE_MODEL")" && pwd)"
    model_args=(--mount "type=bind,src=$model_dir,dst=/tmp/smoke-model,readonly"
        -e "MJ_MODEL=/tmp/smoke-model/${MJ_SMOKE_MODEL##*/}")
fi
echo "Checking ROS topics on the pinned MuJoCo base"
bash test/docker/round-trip.sh "$sim_user" "${model_args[@]}" \
    "$layer" mj-up headless --steps "${MJ_SMOKE_STEPS:-1500}"

echo "Checking ROS topics on the ROS-free Noble base"
bash test/docker/round-trip.sh 1001:1001 \
    --mount "type=bind,src=$PWD/test/docker/publish.py,dst=/smoke-publish.py,readonly" \
    "$plain_layer" /opt/mujoco-venv/bin/python /smoke-publish.py
