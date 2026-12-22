set -euo pipefail
ros2 topic list --no-daemon --spin-time 5
python3 /probe/observe.py isolate --domain "$1"
