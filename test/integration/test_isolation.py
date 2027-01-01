import os
import subprocess
import tempfile
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent


class IsolationTest(unittest.TestCase):
    def script(self, *args, **env):
        return subprocess.run(
            ["bash", "-c", 'docker() { echo "$@"; return 99; }; source "$@"', "test", *args],
            cwd=HERE, env={"PATH": os.environ["PATH"], **env}, text=True, capture_output=True)

    def test_hook_requires_peer(self):
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "evidence"
            result = self.script("run.sh", "hook", "image", str(output))
            self.assertIn("MJ_INTEGRATION_REMOTE_HOST", result.stderr)
            self.assertFalse(output.exists())

    def test_probe_labels(self):
        result = self.script("remote-isolation.sh", MUJOCO_ROS_IO_DOCKER_LABELS="team=x owner=y")
        self.assertIn("--label team=x --label owner=y", result.stdout)
        self.assertNotIn("--label", self.script("remote-isolation.sh").stdout)

    def run_remote_probe(self):
        shell = """
            set -euo pipefail
            source ../docker/env.sh
            source ./remote-probe.sh
            ssh_options=()
            remote=peer
            ssh() {
                while [[ $# -gt 0 && $1 != peer ]]; do shift; done
                shift
                unset MUJOCO_ROS_IO_DOCKER_LABELS
                docker() { echo "$@"; echo 'peer failure' >&2; return 42; }
                export -f docker
                bash -c "$*"
            }
            remote_probe 73 isolate "$1" "$1/probe.log"
        """
        with tempfile.TemporaryDirectory() as root:
            output = Path(root)
            (output / "controls.csv").touch()
            result = subprocess.run(
                ["bash", "-c", shell, "test", output], cwd=HERE, text=True, capture_output=True,
                env={"PATH": os.environ["PATH"], "MUJOCO_ROS_IO_DOCKER_LABELS": "team=x owner=y note=it's"})
            self.assertNotEqual(result.returncode, 0)
            log = output / "probe.log"
            self.assertTrue(log.exists(), result.stderr)
            return result.stderr, log.read_text()

    def test_remote_bundle(self):
        _, log = self.run_remote_probe()
        self.assertIn("bash /probe/isolate.sh 73", log)

    def test_remote_labels(self):
        _, log = self.run_remote_probe()
        self.assertIn("--label team=x --label owner=y --label note=it's", log)

    def test_remote_failure(self):
        stderr, _ = self.run_remote_probe()
        self.assertIn("Cross-NUC probe failed on peer", stderr)
        self.assertIn("peer failure", stderr)

    def test_default_domain(self):
        result = self.script("remote-isolation.sh", "")
        self.assertIn("ROS_DOMAIN_ID=0", result.stdout)

    def test_probe_domain(self):
        result = self.script("remote-isolation.sh", "0", MJ_INTEGRATION_PEER_IMAGE="runtime")
        self.assertIn("ROS_DOMAIN_ID=0", result.stdout)
        self.assertIn("runtime bash /probe/isolate.sh 0", result.stdout)

    def test_wheel_evidence(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "controls.csv"
            header = "sim_s,left_ctrl,right_ctrl,left_rad_s,right_rad_s\n"
            for mode, row, expected in [("isolate", "0,0,0,0", True), ("isolate", "0,0,1,0", False),
                                        ("drive", "10,10,0,0", False), ("drive", "10,10,2,2", True)]:
                path.write_text(header + f"1,{row}\n2,{row}\n")
                result = subprocess.run(["python3", "wheels.py", mode, path], cwd=HERE, capture_output=True)
                self.assertEqual(result.returncode == 0, expected, result.stderr)

    def test_positive_probe(self):
        result = self.script("remote-isolation.sh", "73", "drive")
        self.assertIn("observe.py drive --domain 73", result.stdout)


if __name__ == "__main__":
    unittest.main()
