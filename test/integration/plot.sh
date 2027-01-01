set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../docker/env.sh"
image="${1:?Specify the ROS layer image}"
out="$(realpath "${2:?Specify an existing evidence directory}")"
cd "$(dirname "${BASH_SOURCE[0]}")"
docker run --rm "${docker_labels[@]}" --user "$(id -u):$(id -g)" -e HOME=/tmp \
    -v "$PWD/plot.py:/plot.py:ro" -v "$out:/evidence" --entrypoint bash "$image" -ec '
        python=/opt/mujoco-venv/bin/python
        "$python" -m pip install --quiet --target /tmp/plot-deps matplotlib==3.10.8 numpy==1.26.4
        PYTHONPATH=/tmp/plot-deps "$python" -S /plot.py /evidence/samples.csv /evidence
    '
