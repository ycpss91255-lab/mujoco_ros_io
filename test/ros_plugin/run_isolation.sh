set -euo pipefail

simulator="${1:?Pass the Jazzy test container with host networking}"
work="${2:?Pass the host directory mounted at /work}"
python="${3:?Pass the Python executable inside the simulator container}"
root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
state="$(mktemp -d "$work/isolation.XXXXXXXX")"
name="mujoco-ros-io-2-peer-${state##*.}"
mounted="/work/${state##*/}"
cp "$root/isolation.py" "$state"
docker run -d --rm --label owner=mujoco_ros_io-2 --name "$name" --network host \
    --ipc "container:$simulator" -v "$state:/probe" ros:jazzy sleep 90
trap 'docker stop "$name" >/dev/null' EXIT
docker exec "$simulator" bash -ec '
    source /opt/ros/jazzy/setup.bash
    exec env -u ROS_DOMAIN_ID -u ROS_AUTOMATIC_DISCOVERY_RANGE -u ROS_LOCALHOST_ONLY "$1" \
        "$2/isolation.py" simulate "$2" --ros-args \
        -r /clock:=/mujoco_ros_io_isolation_test/clock \
        -r /joint_states:=/mujoco_ros_io_isolation_test/joint_states \
        -r /cmd_vel:=/mujoco_ros_io_isolation_test/cmd_vel
' bash "$python" "$mounted" &
simulation=$!
docker exec -e ROS_DOMAIN_ID=0 -e ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET "$name" \
    bash -ec 'source /opt/ros/jazzy/setup.bash && python3 /probe/isolation.py isolated /probe'
docker exec -e ROS_DOMAIN_ID=73 -e ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST "$name" \
    bash -ec 'source /opt/ros/jazzy/setup.bash && python3 /probe/isolation.py matched /probe'
wait "$simulation"
