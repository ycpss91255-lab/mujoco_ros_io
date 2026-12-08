#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
read -r revision < "$root/config/mujoco.sha"
[[ "$revision" =~ ^[[:xdigit:]]{40}$ ]]
image="${1:-mujoco-stream:pinned}"
checkout="$(mktemp -d "${PWD}/.mujoco-build.XXXXXX")"
trap 'rm -rf -- "$checkout"' EXIT
git -C "$checkout" init -q
git -C "$checkout" fetch --depth=1 https://github.com/ycpss91255-lab/mujoco.git "$revision"
git -C "$checkout" checkout --detach FETCH_HEAD
test "$(git -C "$checkout" rev-parse HEAD)" = "$revision"
docker build --target stream --label owner=mujoco_ros_io-3 \
    --label "org.opencontainers.image.revision=$revision" \
    --build-arg TEST_TOOLS_IMAGE=ghcr.io/ycpss91255-lab/test-tools:v0.43.0-rc9 \
    --tag "$image" "$checkout"
