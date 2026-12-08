set -eo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
mujoco_checkout="${1:?Pass the verified MuJoCo source checkout}"
test -f "$mujoco_checkout/framework/mj_devkit/io.py"
source /opt/ros/jazzy/setup.bash
export PYTHONPATH="$mujoco_checkout/framework:$mujoco_checkout${PYTHONPATH:+:$PYTHONPATH}"
cd "$root/plugin"
cargo test --locked
maturin develop --locked
python -m pytest -q "$root/test/ros_plugin"
