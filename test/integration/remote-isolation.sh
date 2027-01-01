set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../docker/env.sh"
cd "$(dirname "${BASH_SOURCE[0]}")"
domain="${1:-73}"
case "${2:-isolate}" in
    isolate) probe=(bash /probe/isolate.sh "$domain") ;;
    drive) probe=(python3 /probe/observe.py drive --domain "$domain") ;;
    *) exit 2 ;;
esac
docker run --rm "${docker_labels[@]}" --network host \
    -e "ROS_DOMAIN_ID=$domain" -e ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET -e MJ_ROS_DISCOVERY_RANGE=SUBNET \
    --mount "type=bind,src=$PWD,dst=/probe,readonly" "${MJ_INTEGRATION_PEER_IMAGE:-ros:jazzy}" "${probe[@]}"
