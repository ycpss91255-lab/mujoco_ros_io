#!/usr/bin/env bash
ros_io_escape() {
    python3 -IS -c '
import sys

escapes = {code: f"\\x{code:02x}" for code in (*range(32), *range(127, 160))}
escapes.update(str.maketrans({
    "\\": "\\\\", "\n": "\\n", "\t": "\\t", "\r": "\\r",
    "\u2028": "\\u2028", "\u2029": "\\u2029",
}))
message = sys.stdin.buffer.read().decode("utf-8", "surrogateescape")
sys.stdout.buffer.write(message.translate(escapes).encode("utf-8", "surrogateescape"))
'
}

ros_io_error() {
    printf 'ros_io error: %s\n' "$(printf '%s' "$1" | ros_io_escape)" >&2
    exit 1
}

ros_io_setup() {
    local -
    local discovery_range="${ROS_AUTOMATIC_DISCOVERY_RANGE:-LOCALHOST}"
    local domain="${ROS_DOMAIN_ID:-0}"
    local profile="${FASTRTPS_DEFAULT_PROFILES_FILE:-}"
    local peers="${ROS_STATIC_PEERS:-}"
    local rmw="${RMW_IMPLEMENTATION:-rmw_fastrtps_cpp}"
    local bundled=/etc/mujoco_ros_io/fastdds-localhost.xml
    local custom=false

    if [[ "$discovery_range" != LOCALHOST && "$discovery_range" != SUBNET ]]; then
        ros_io_error "invalid ROS_AUTOMATIC_DISCOVERY_RANGE '$discovery_range'; use LOCALHOST or SUBNET"
    fi
    if [[ "$discovery_range" == LOCALHOST && -n "$peers" ]]; then
        ros_io_error "ROS_STATIC_PEERS requires ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET"
    fi
    if [[ -n "${ROS_DISCOVERY_SERVER:-}" ]]; then
        ros_io_error "ROS_DISCOVERY_SERVER is not supported; unset it"
    fi
    if [[ -n "${ROS_LOCALHOST_ONLY:-}" ]]; then
        ros_io_error "ROS_LOCALHOST_ONLY is not supported; use ROS_AUTOMATIC_DISCOVERY_RANGE"
    fi
    if [[ "$rmw" != rmw_fastrtps_cpp ]]; then
        ros_io_error "unsupported RMW_IMPLEMENTATION '$rmw'; use rmw_fastrtps_cpp"
    fi
    if [[ ! "$domain" =~ ^(0|[1-9][0-9]{0,2})$ ]] || (( domain > 232 )); then
        ros_io_error "invalid ROS_DOMAIN_ID '$domain'; use an integer from 0 to 232"
    fi
    if [[ "$discovery_range" == LOCALHOST && ( -z "$profile" || "$profile" == "$bundled" ) ]]; then
        profile="$bundled"
    elif [[ -n "$profile" ]]; then
        if [[ ! -f "$profile" || ! -r "$profile" ]]; then
            ros_io_error "cannot read Fast DDS profile $profile"
        fi
        custom=true
    fi

    unset ROS_DISCOVERY_SERVER ROS_LOCALHOST_ONLY
    set +u
    if [[ -r /mujoco-entrypoint.sh ]]; then
        source /mujoco-entrypoint.sh
    fi
    set +u
    source /opt/ros/jazzy/setup.bash --

    export ROS_DOMAIN_ID="$domain"
    export RMW_IMPLEMENTATION="$rmw"
    export ROS_AUTOMATIC_DISCOVERY_RANGE="$discovery_range"
    unset ROS_STATIC_PEERS FASTRTPS_DEFAULT_PROFILES_FILE
    if [[ -n "$peers" ]]; then
        export ROS_STATIC_PEERS="$peers"
    fi
    if [[ -n "$profile" ]]; then
        export FASTRTPS_DEFAULT_PROFILES_FILE="$profile"
        if [[ "$custom" == true ]]; then
            profile="$(printf '%s' "$profile" | ros_io_escape)"
            printf "ros_io warning: custom Fast DDS profile %s; isolation is the user's responsibility\n" "$profile" >&2
        else
            export ROS_AUTOMATIC_DISCOVERY_RANGE=SYSTEM_DEFAULT
        fi
    fi
    printf 'ros_io discovery: range=%s domain=%s profile=%s\n' "$discovery_range" "$domain" "${profile:-none}" >&2
    export ROS_IO_INITIALIZED=1
}
if [[ "${ROS_IO_INITIALIZED:-}" != 1 ]]; then
    ros_io_setup "$@"
fi
unset -f ros_io_setup ros_io_error ros_io_escape
