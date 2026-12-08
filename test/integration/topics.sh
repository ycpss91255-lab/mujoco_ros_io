set -euo pipefail
topics=(/clock /joint_states)
fields=(clock name)
if [[ "$1" == hook ]]; then
    topics+=(/camera_bot/camera/{color,depth}/{image_raw,camera_info}
             /robot_chassis/{scan,points} /robot_imu/data)
    fields+=(header header header header header header header)
fi
ros2 topic list --no-daemon --spin-time 5 | tee /evidence/topics.log
for index in "${!topics[@]}"; do
    topic="${topics[index]}"
    file="${topic:1}"
    file="${file//\//_}"
    grep -Fx "$topic" /evidence/topics.log
    timeout 15s ros2 topic echo --once --no-daemon --spin-time 5 --field "${fields[index]}" "$topic" \
        >"/evidence/$file.echo"
    test -s "/evidence/$file.echo"
    status=0
    timeout 16s env PYTHONUNBUFFERED=1 ros2 topic hz --spin-time 5 "$topic" >"/evidence/$file.hz" || status=$?
    [[ "$status" == 124 ]]
    grep -Em1 'average rate: [1-9]' "/evidence/$file.hz"
done
