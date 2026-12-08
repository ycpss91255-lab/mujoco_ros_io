#!/usr/bin/env bash
set -eo pipefail
if [[ "${MJ_IO_PLUGIN:-}" != mujoco_ros_io:setup ]]; then
    echo 'Expected MJ_IO_PLUGIN=mujoco_ros_io:setup after entrypoint initialization' >&2
    exit 1
fi
test "$ROS_DOMAIN_ID" = 73
test "$ROS_AUTOMATIC_DISCOVERY_RANGE" = "${MJ_ROS_DISCOVERY_RANGE:-LOCALHOST}"
"${MJ_PYTHON:-python3}" - <<'PY'
import subprocess

import mujoco_ros_io
from mujoco_ros_io import _native

assert callable(mujoco_ros_io.setup)
libraries = subprocess.check_output(["ldd", _native.__file__], text=True)
print(libraries, end="")
assert "not found" not in libraries
assert "librcl.so" in libraries
PY
