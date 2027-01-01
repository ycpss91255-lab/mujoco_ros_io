set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../docker/env.sh"
image="${1:?Specify the OutputHub ROS layer image}"
out="$(realpath -m "${2:?Specify a new evidence directory}")"
mode="${3:-full}"
case "$mode" in
    full|viewer-only) ;;
    *) printf 'Unknown video mode: %s\n' "$mode" >&2; exit 2 ;;
esac
cd "$(dirname "${BASH_SOURCE[0]}")"
mkdir "$out"
ids=()
cleanup() {
    local result=$?
    for id in "${ids[@]}"; do
        docker logs "$id" >"$out/$id.log" 2>&1 || result=1
        docker rm -f "$id" >/dev/null || result=1
    done
    exit "$result"
}
trap cleanup EXIT
docker_build --iidfile "$out/recorder-image" - <recorder.Dockerfile
recorder="$(cat "$out/recorder-image")"
media=jrottenberg/ffmpeg@sha256:292a972c60356abd651d9a4f9c808c13e7473f65ad400b7eb99215f4e571931d
viewer_image=ghcr.io/ycpss91255-lab/mujoco_web_viewer:0.1.0-rc2
sim_render="${MJ_VIDEO_SIM_RENDER_NODE:-/dev/dri/renderD128}"
viewer_render="${MJ_VIDEO_VIEWER_RENDER_NODE:-/dev/dri/renderD128}"
sim_gpu=(--device "$sim_render" --group-add "$(stat -c %g "$sim_render")")
viewer_gpu=(--device "$viewer_render" --group-add "$(stat -c %g "$viewer_render")")
sim_user="$(bind_user)"
user=(--user "$sim_user" -e HOME=/tmp)
ros=(-e ROS_DOMAIN_ID=73)
sim=$(docker run -d --init "${docker_labels[@]}" "${user[@]}" "${ros[@]}" "${sim_gpu[@]}" \
    -e MJ_WS_PORT=19074 -e "MJ_WS_RATE_HZ=${MJ_VIDEO_STREAM_HZ:-100}" \
    -e MJ_INTEGRATION_MODE=hook -e "MJ_INTEGRATION_VIDEO_MODE=$mode" \
    -v "$PWD:/probe:ro" -v "$out:/evidence" "$image" \
    mj-up scene /opt/mujoco/example/warehouse_pushback.yaml --driver /probe/warehouse.py)
ids+=("$sim")
peer=(--network "container:$sim" "${docker_labels[@]}")
viewer=$(docker run -d "${peer[@]}" -e MJ_WS_HOST=127.0.0.1 -e MJ_WS_PORT=19074 \
    -e MJ_WS_AUTH_KEY= -e SERVE_PORT=tcp://127.0.0.1:19075 "$viewer_image")
ids+=("$viewer")
browser=$(docker run -d "${peer[@]}" --init "${viewer_gpu[@]}" \
    -v "$PWD/record_viewer.py:/record.py:ro" -v "$out:/video" \
    "$recorder" python /record.py http://127.0.0.1:19075/ /video)
ids+=("$browser")
peer_user="$(peer_uid "$sim_user"):${sim_user#*:}"
driver=$(docker run -d "${peer[@]}" --user "$peer_user" -e HOME=/tmp "${localhost_profile[@]}" "${ros[@]}" -v "$PWD:/probe:ro" -v "$out:/evidence" ros:jazzy \
    timeout 110s python3 /probe/commands.py video /evidence)
ids+=("$driver")
test "$(docker wait "$browser")" = 0
test "$(docker wait "$driver")" = 0
docker run --rm "${docker_labels[@]}" -v "$out:/video:ro" --entrypoint ffprobe "$media" \
    -v error -select_streams v:0 -count_frames -show_frames -show_streams -show_format \
    -show_entries stream=r_frame_rate,avg_frame_rate,nb_frames,nb_read_frames,duration:format=duration:frame=best_effort_timestamp_time \
    -of json /video/warehouse.webm >"$out/ffprobe.json"
docker run --rm "${docker_labels[@]}" -v "$out:/video:ro" "$media" \
    -hide_banner -nostats -progress pipe:1 -i /video/warehouse.webm \
    -vf mpdecimate=hi=0:lo=0:frac=0,showinfo -fps_mode passthrough -f null - \
    >"$out/mpdecimate-progress.log" 2>"$out/mpdecimate.log"
python3 video_metrics.py "$out" "$mode"
