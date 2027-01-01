#!/usr/bin/env bash
set -eo pipefail
if [[ "${MJ_IO_PLUGIN:-}" != mujoco_ros_io:setup ]]; then
    echo 'Expected MJ_IO_PLUGIN=mujoco_ros_io:setup after entrypoint initialization' >&2
    exit 1
fi
test "$ROS_DOMAIN_ID" = 73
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
if [[ -n "${EXPECTED_PROFILE:-}" ]]; then
    test "$ROS_AUTOMATIC_DISCOVERY_RANGE" = LOCALHOST
    test "${FASTRTPS_DEFAULT_PROFILES_FILE:-}" = "$EXPECTED_PROFILE"
elif [[ "${MJ_ROS_DISCOVERY_RANGE:-LOCALHOST}" == LOCALHOST ]]; then
    test -r "${FASTRTPS_DEFAULT_PROFILES_FILE:?missing LOCALHOST profile}"
    test "$ROS_AUTOMATIC_DISCOVERY_RANGE" = SYSTEM_DEFAULT
else
    test "$ROS_AUTOMATIC_DISCOVERY_RANGE" = SUBNET
    test -z "${FASTRTPS_DEFAULT_PROFILES_FILE+x}"
fi
