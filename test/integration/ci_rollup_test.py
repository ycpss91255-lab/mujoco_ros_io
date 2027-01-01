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
        cls.workflow = yaml.load(workflow.read_text(), Loader=yaml.BaseLoader)
        cls.jobs = cls.workflow["jobs"]

    def test_docker_build_does_not_suppress_command_failures(self):
        dockerfile = (self.root / "Dockerfile").read_text()
        instructions = [line for line in dockerfile.splitlines() if not line.lstrip().startswith("#")]
        self.assertFalse([line for line in instructions if "|| true" in line])

    def test_isolation_in_ci(self):
        steps = self.jobs["workflow-test"]["steps"]
        self.assertIn("python3 test/integration/test_isolation.py -v", [s.get("run") for s in steps])

    def test_rollup_precedes_publication(self):
        self.assertIn("ci-rollup", self.jobs)
        rollup = self.jobs["ci-rollup"]
        self.assertEqual(rollup["if"], "always()")
        self.assertCountEqual(rollup["needs"], self.jobs.keys() - {"ci-rollup", "publish-image"})

    def test_base_provenance(self):
        steps = self.jobs["publish-image"]["steps"]
        runtime = next(step for step in steps if step.get("id") == "runtime")
        self.assertIn("io.mujoco_ros_io.mujoco.revision=${{ steps.base.outputs.revision }} ${{ steps.base.outputs.image }}",
                      runtime["with"]["labels"])
        notes = steps[-1]
        self.assertEqual(notes["env"]["BASE_IMAGE"], "${{ steps.base.outputs.image }}")
        self.assertIn('"$BASE_SHA" "$BASE_IMAGE"', notes["run"])

    def test_tag_publication(self):
        self.assertIn("verify-tag-on-main", self.jobs.keys())
        verify = self.jobs["verify-tag-on-main"]
        self.assertEqual(verify["if"], "github.ref_type == 'tag'")
        self.assertIn("verify-tag-on-main", self.jobs["call-release"]["needs"])
        publish = self.jobs["publish-image"]
        self.assertCountEqual(publish["needs"], ["ci-rollup", "call-release", "verify-tag-on-main"])
        self.assertIn("!cancelled() && github.ref_type == 'tag'", publish["if"])
        for job in publish["needs"]:
            self.assertIn("needs." + job + ".result", publish["steps"][0]["env"]["RESULTS"])

    def test_merge_queue_trigger(self):
        self.assertEqual(
            self.workflow["on"].get("merge_group"), {"types": ["checks_requested"]}
        )

    def test_integration_suite_runs_in_ci(self):
        job = self.jobs.get("workflow-test", {})
        self.assertIn(
            "python3 test/integration/ci_rollup_test.py -v",
            [step.get("run") for step in job.get("steps", [])],
        )

    def test_merge_queue_build_requires_trust(self):
        build = self.jobs["call-docker-build"]
        self.assertEqual(build.get("needs"), "workflow-test")
        self.assertEqual(
            build["with"].get("merge_group_same_repo"),
            "${{ needs.workflow-test.outputs.merge_group_same_repo }}",
        )
        test_job = self.jobs["workflow-test"]
        self.assertEqual(test_job["permissions"].get("pull-requests"), "read")
        self.assertEqual(
            test_job["outputs"]["merge_group_same_repo"], "${{ steps.trust.outputs.same_repo }}"
        )
        trust = next(step for step in test_job["steps"] if step.get("id") == "trust")
        self.assertEqual(trust["if"], "github.event_name == 'merge_group'")
        self.assertIn(".base/script/ci/merge_group_trust.sh", trust["run"])

    def test_docker_smoke_is_required(self):
        self.assertIn("docker-smoke", self.jobs["ci-rollup"]["needs"])
        job = self.jobs["docker-smoke"]
        self.assertIn(
            "bash test/docker/smoke.sh",
            [step.get("run") for step in job["steps"]],
        )

    def test_rollup_checks_results(self):
        self.assertIn("ci-rollup", self.jobs)
        step = self.jobs["ci-rollup"]["steps"][0]
        self.assertEqual(step["env"]["NEEDS"], "${{ toJSON(needs) }}")
        cases = [
            ("refs/pull/1/merge", "success", "skipped", "success", 0),
            ("refs/pull/1/merge", "success", "skipped", "failure", 1),
            ("refs/pull/1/merge", "success", "skipped", "cancelled", 1),
            ("refs/pull/1/merge", "success", "skipped", "skipped", 1),
            ("refs/pull/1/merge", "success", "failure", "success", 1),
            ("refs/pull/1/merge", "failure", "skipped", "success", 1),
            ("refs/pull/1/merge", "cancelled", "skipped", "success", 1),
            ("refs/pull/1/merge", "skipped", "skipped", "success", 1),
            ("refs/tags/v1.0.0", "success", "success", "success", 0),
            ("refs/tags/v1.0.0", "success", "skipped", "success", 1),
            ("refs/tags/v1.0.0", "success", "cancelled", "success", 1),
        ]
        for ref, build_result, release_result, plugin_result, expected in cases:
            with self.subTest(ref=ref, build=build_result, release=release_result,
                              plugin=plugin_result):
                needs = {
                    "call-docker-build": {"result": build_result},
                    "call-release": {"result": release_result},
                    "verify-tag-on-main": {"result": release_result},
                    "docker-smoke": {"result": "success"},
                    "plugin-test": {"result": plugin_result},
                    "workflow-test": {"result": "success"},
                }
                result = subprocess.run(
                    ["bash", "-c", step["run"]],
                    env=dict(os.environ, GITHUB_REF=ref, NEEDS=json.dumps(needs)),
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)

        for outcome in ("skipped", "failure", "cancelled"):
            needs = {name: {"result": "success"} for name in self.jobs["ci-rollup"]["needs"]}
            needs["verify-tag-on-main"] = {"result": outcome}
            result = subprocess.run(
                ["bash", "-c", step["run"]],
                env=dict(os.environ, GITHUB_REF="refs/tags/v1.0.0", NEEDS=json.dumps(needs)),
                capture_output=True,
            )
            self.assertEqual(result.returncode, 1)

        invalid_needs = [
            {},
            {"call-release": {"result": "skipped"}},
            {
                "call-docker-build": {"result": "success"},
                "call-release": {"result": "skipped"},
                "workflow-test": {"result": "success"},
            },
            {
                "call-docker-build": {"result": "success"},
                "call-release": {"result": "skipped"},
                "plugin-test": {"result": "success"},
                "workflow-test": {"result": "failure"},
            },
        ]
        for smoke_result in ("failure", "cancelled", "skipped"):
            invalid_needs.append({
                name: {"result": "skipped" if name in ("call-release", "verify-tag-on-main") else "success"}
                for name in self.jobs["ci-rollup"]["needs"]
            })
            invalid_needs[-1]["docker-smoke"]["result"] = smoke_result
        for needs in invalid_needs:
            with self.subTest(needs=needs):
                result = subprocess.run(
                    ["bash", "-c", step["run"]],
                    env=dict(os.environ, GITHUB_REF="refs/heads/main", NEEDS=json.dumps(needs)),
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
