#!/usr/bin/env bash

docker_builder="${MUJOCO_ROS_IO_DOCKER_BUILDER:-}"
docker_prefix="${MUJOCO_ROS_IO_DOCKER_IMAGE_PREFIX:-}"
if [[ -n "$docker_builder" && ! "$docker_builder" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$ ]]; then
    printf 'Invalid MUJOCO_ROS_IO_DOCKER_BUILDER: expected a builder name, got %q\n' "$docker_builder" >&2
    return 1
fi
component='[a-z0-9]+(([._]|__|-+)[a-z0-9]+)*'
if [[ -n "$docker_prefix" && ! "$docker_prefix" =~ ^$component(/$component)*$ ]]; then
    printf 'Invalid MUJOCO_ROS_IO_DOCKER_IMAGE_PREFIX: expected a lowercase repository path without a tag, got %q\n' "$docker_prefix" >&2
    return 1
fi

docker_labels=()
label_input="${MUJOCO_ROS_IO_DOCKER_LABELS:-}"
read -r -a entries <<< "${label_input//$'\n'/ }"
for entry in "${entries[@]}"; do
    if [[ "$entry" != *=* || "$entry" == =* ]]; then
        printf 'Invalid MUJOCO_ROS_IO_DOCKER_LABELS entry %q: expected key=value with a nonempty key\n' "$entry" >&2
        return 1
    fi
    docker_labels+=(--label "$entry")
done

docker_build() {
    if [[ -n "$docker_builder" ]]; then
        docker buildx build --builder "$docker_builder" --load "${docker_labels[@]}" "$@"
    else
        docker build "${docker_labels[@]}" "$@"
    fi
}
