#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
image="$(sed -n 's/^ARG MUJOCO_IMAGE=//p' Dockerfile)"
revision="$(cat config/mujoco.sha)"
[[ "$image" =~ ^ghcr\.io/ycpss91255-lab/mujoco:v[0-9A-Za-z.-]+@sha256:[0-9a-f]{64}$ ]]
[[ "$revision" =~ ^[0-9a-f]{40}$ ]]
docker pull "$image" >&2
actual="$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$image")"
if [[ "$actual" != "$revision" ]]; then
    printf 'Expected MuJoCo revision %s on %s, got %s\n' "$revision" "$image" "$actual" >&2
    exit 1
fi
printf '%s\n' "$image"
