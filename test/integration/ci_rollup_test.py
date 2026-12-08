import json
import os
from pathlib import Path
import subprocess
import unittest

import yaml


class RollupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[2]
        workflow = cls.root / ".github/workflows/main.yaml"
        cls.jobs = yaml.safe_load(workflow.read_text())["jobs"]

    def test_docker_build_does_not_suppress_command_failures(self):
        dockerfile = (self.root / "Dockerfile").read_text()
        instructions = [line for line in dockerfile.splitlines() if not line.lstrip().startswith("#")]
        self.assertFalse([line for line in instructions if "|| true" in line])

    def test_rollup_needs_every_other_job(self):
        self.assertIn("ci-rollup", self.jobs)
        rollup = self.jobs["ci-rollup"]
        self.assertEqual(rollup["if"], "always()")
        self.assertCountEqual(rollup["needs"], self.jobs.keys() - {"ci-rollup"})

    def test_rollup_checks_results(self):
        self.assertIn("ci-rollup", self.jobs)
        step = self.jobs["ci-rollup"]["steps"][0]
        self.assertEqual(step["env"]["NEEDS"], "${{ toJSON(needs) }}")
        cases = [
            ("refs/pull/1/merge", "success", "skipped", 0),
            ("refs/pull/1/merge", "success", "failure", 1),
            ("refs/pull/1/merge", "failure", "skipped", 1),
            ("refs/pull/1/merge", "cancelled", "skipped", 1),
            ("refs/pull/1/merge", "skipped", "skipped", 1),
            ("refs/tags/v1.0.0", "success", "success", 0),
            ("refs/tags/v1.0.0", "success", "skipped", 1),
            ("refs/tags/v1.0.0", "success", "cancelled", 1),
        ]
        for ref, build_result, release_result, expected in cases:
            with self.subTest(ref=ref, build=build_result, release=release_result):
                needs = {
                    "call-docker-build": {"result": build_result},
                    "call-release": {"result": release_result},
                }
                result = subprocess.run(
                    ["bash", "-c", step["run"]],
                    env=dict(os.environ, GITHUB_REF=ref, NEEDS=json.dumps(needs)),
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)

        result = subprocess.run(
            ["bash", "-c", step["run"]],
            env=dict(os.environ, GITHUB_REF="refs/pull/1/merge", NEEDS="{}"),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
