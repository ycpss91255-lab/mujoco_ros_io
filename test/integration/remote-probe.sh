remote_probe() {
    local domain=$1 action=$2 directory=$3 log=$4 offset labels
    offset=$(( $(wc -l <"$directory/controls.csv") - 1 ))
    labels="${label_input//\'/\'\\\'\'}"
    if ! tar -C .. -cf - integration/{observe.py,isolate.sh,remote-isolation.sh} docker/env.sh |
        ssh "${ssh_options[@]}" "$remote" "export MUJOCO_ROS_IO_DOCKER_LABELS='$labels';" 'set -eu
            scratch=$(mktemp -d)
            trap "rm -rf -- \"$scratch\"" EXIT
            tar -xf - -C "$scratch"
            printf "Probe host: %s\n" "$(hostname -s)"
            bash "$scratch/integration/remote-isolation.sh"' "$domain" "$action" >"$log" 2>&1; then
        cat "$log" >&2
        printf 'Cross-NUC probe failed on %s\n' "$remote" >&2
        exit 1
    fi
    if grep -Fxq "Probe host: $(hostname -s)" "$log"; then
        printf 'Cross-NUC probe ran on the simulator host\n' >&2
        exit 1
    fi
    python3 wheels.py "$action" "$directory/controls.csv" "$offset" >>"$log"
}
