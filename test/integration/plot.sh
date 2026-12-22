set -euo pipefail
image="${1:?Specify the ROS layer image}"
out="$(realpath "${2:?Specify an existing evidence directory}")"
cd "$(dirname "${BASH_SOURCE[0]}")"
docker run --rm --label owner=mujoco_ros_io-4 --user "$(id -u):$(id -g)" -e HOME=/tmp \
    -v "$PWD/plot.py:/plot.py:ro" -v "$out:/evidence" --entrypoint bash "$image" -ec '
        python=/opt/mujoco-venv/bin/python
        "$python" -m pip install --quiet --target /tmp/plot-deps matplotlib==3.10.8 numpy==1.26.4
        PYTHONPATH=/tmp/plot-deps "$python" -S /plot.py /evidence/samples.csv /evidence
    '
