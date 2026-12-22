#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
tag="${GITHUB_REF_NAME}"
pattern='^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z]+(\.[0-9A-Za-z]+)*)?$'
if [[ ! "$tag" =~ $pattern || ${#tag} -gt 128 ]]; then
    echo "Invalid release tag: $tag" >&2
    exit 1
fi
target="$(git rev-parse --verify "refs/tags/$tag^{commit}")"
if [[ "$target" != "$GITHUB_SHA" || "$target" != "$(git rev-parse HEAD)" ]]; then
    echo "$tag does not match the checked-out commit" >&2
    exit 1
fi
if ! git merge-base --is-ancestor "$target" refs/remotes/origin/main; then
    echo "$tag is not reachable from origin/main" >&2
    exit 1
fi
if ! grep -Fxq "## [$tag]" doc/changelog/CHANGELOG.md; then
    echo "Missing changelog section for $tag" >&2
    exit 1
fi
if [[ "$GITHUB_EVENT_NAME" == workflow_dispatch ]]; then
    gh release view "$tag" >/dev/null
fi
