#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
pinned_image="$(sed -n 's/^ARG MUJOCO_IMAGE=//p' "$root/Dockerfile")"
if [[ ! "$pinned_image" =~ ^localhost/mujoco-stream:[0-9a-f]{40}$ ]]; then
    printf 'Expected a MuJoCo SHA in the default base image tag, got %s\n' "$pinned_image" >&2
    exit 1
fi
revision="${pinned_image#localhost/mujoco-stream:}"
if [[ "${1:-}" == --revision ]]; then
    printf '%s\n' "$revision"
    exit 0
fi
image="${1:-$pinned_image}"
labels=()
if [[ -n "${DOCKER_OWNER:-}" ]]; then
    labels=(--label "owner=$DOCKER_OWNER")
fi
checkout="$(mktemp -d "${PWD}/.mujoco-build.XXXXXX")"
trap 'rm -rf -- "$checkout"' EXIT
git -C "$checkout" init -q
git -C "$checkout" fetch --depth=1 https://github.com/ycpss91255-lab/mujoco.git "$revision"
git -C "$checkout" checkout --detach FETCH_HEAD
test "$(git -C "$checkout" rev-parse HEAD)" = "$revision"
test_tools="$(bash "$root/.base/script/ci/testtools_image.sh" "$root/.base")"
docker build --target stream "${labels[@]}" \
    --label "org.opencontainers.image.revision=$revision" \
    --build-arg "TEST_TOOLS_IMAGE=$test_tools" \
    --tag "$image" "$checkout"
