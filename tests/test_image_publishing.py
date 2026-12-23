"""Run the reusable workflow's shell steps with isolated registry boundaries."""

import hashlib
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/workflow-build-push-container-github-registry-mono.yml"
CONFIG = yaml.load(WORKFLOW.read_text(), Loader=yaml.BaseLoader)
JOBS = CONFIG["jobs"]
MANIFEST = '{"schemaVersion":2}'
DIGEST = "sha256:" + hashlib.sha256(MANIFEST.encode()).hexdigest()
IMAGE = "registry.example.test/nachet-export"
SHARED_WORKFLOW_PIN = "f720ad1b945b40a26bd6256c397f79ebff82fdfc"


class ImagePublishingTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="shared-publishing-test-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.calls = self.root / "calls"
        self.output = self.root / "output"
        fake = self.root / "fake"
        fake.write_text("""#!/bin/bash
set -eu
command_name=$(basename "$0")
printf '%s\n' "$command_name $*" >> "$CALLS"
case "$command_name" in
  gh) printf '%s\n' "$LATEST_RUN" ;;
  docker)
    if [ "$3" = inspect ]; then printf '%s' "$PUBLISHED_MANIFEST"; fi ;;
  cosign)
    if [ "$1" = verify ]; then
      attempts=$(grep -c '^cosign verify ' "$CALLS")
      if [ -n "${COSIGN_VERIFY_SUCCEEDS_ON:-}" ] &&
          [ "$attempts" -lt "$COSIGN_VERIFY_SUCCEEDS_ON" ]; then
        exit 1
      fi
    fi
    if [ "${COSIGN_FAIL:-}" = "$1" ]; then exit 1; fi ;;
esac
""")
        fake.chmod(0o755)
        for command in ("gh", "docker", "cosign"):
            (self.root / command).symlink_to(fake)
        self.steps = JOBS["build-push-image"]["steps"] + JOBS["sign-and-publish"]["steps"]

    def run_steps(self, *names, **overrides):
        self.calls.write_text("")
        self.output.write_text("")
        script = "\n".join(
            next(step["run"] for step in self.steps if step["name"] == name)
            for name in names
        )
        environment = {
            **os.environ,
            "PATH": str(self.root) + os.pathsep + os.environ["PATH"],
            "CALLS": str(self.calls),
            "GITHUB_OUTPUT": str(self.output),
            "LATEST_RUN": "200",
            "GITHUB_RUN_ID": "200",
            "GITHUB_EVENT_NAME": "push",
            "GITHUB_REPOSITORY": "ai-cfia/nachet",
            "GITHUB_SHA": "main-commit",
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_HEAD_REF": "",
            "WORKFLOW_NAME": "MLOps export build and publish",
            "IMAGE": IMAGE,
            "IMAGE_DIGEST": DIGEST,
            "RELEASE_VERSION": "0.2.2",
            "COMMIT_TAG": "custom-commit-tag",
            "PR_TAG": "1104",
            "MERGED": "false",
            "TARGET_BRANCH": "stack-parent",
            "SIGN_AND_PUBLISH": "true",
            "REGISTRY_CACHE": "true",
            "PUSH_IMAGE": "true",
            "COSIGN_VERIFY_RETRY_DELAY_SECONDS": "0",
            "PUBLISHED_MANIFEST": MANIFEST,
            **overrides,
        }
        return subprocess.run(
            ["bash", "-e", "-c", script], env=environment,
            capture_output=True, text=True, check=False, timeout=10,
        )

    def outputs(self):
        lines = iter(self.output.read_text().splitlines())
        result = {}
        for line in lines:
            if "<<" in line:
                name, delimiter = line.split("<<", 1)
                values = []
                for value in lines:
                    if value == delimiter:
                        break
                    values.append(value)
                result[name] = "\n".join(values)
            else:
                name, value = line.split("=", 1)
                result[name] = value
        return result

    def test_main_build_uses_the_push_commit_and_main_cache(self):
        result = self.run_steps("Resolve image tags and cache")
        self.assertEqual(result.returncode, 0, result.stderr)
        output = self.outputs()
        self.assertEqual(output["tags"].splitlines(), [IMAGE + ":main-commit", IMAGE + ":0.2.2"])
        self.assertEqual(output["cache-from"], f"type=registry,ref={IMAGE}:cache-merged-amd64")
        self.assertEqual(output["cache-to"], f"type=registry,ref={IMAGE}:cache-merged-amd64,mode=min")

    def test_nested_sbom_workflows_use_the_fully_pinned_revision(self):
        for name in ("backend-sbom", "frontend-sbom"):
            with self.subTest(name=name):
                self.assertTrue(
                    JOBS[name]["uses"].endswith("@" + SHARED_WORKFLOW_PIN)
                )

    def test_preview_reserves_main_and_preserves_review_tags(self):
        for branch in ("feature/child", "main"):
            with self.subTest(branch=branch):
                result = self.run_steps(
                    "Resolve image tags and cache", GITHUB_EVENT_NAME="pull_request",
                    GITHUB_REF="refs/pull/1104/merge", GITHUB_HEAD_REF=branch,
                    COMMIT_TAG="main",
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                output = self.outputs()
                tags = output["tags"].splitlines()
                expected = [IMAGE + ":main-commit", IMAGE + ":0.2.2", IMAGE + ":1104"]
                if branch != "main":
                    expected.append(IMAGE + ":feature-child")
                self.assertEqual(tags, expected)
                self.assertNotIn(IMAGE + ":main", tags)
                self.assertIn(":cache-pr-amd64", output["cache-from"])
                self.assertIn(":cache-merged-amd64", output["cache-from"])
                self.assertEqual(output["cache-to"], f"type=registry,ref={IMAGE}:cache-pr-amd64,mode=min")
        result = self.run_steps("Resolve image tags and cache", RELEASE_VERSION="main")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.output.read_text(), "")

    def test_fork_preview_builds_without_registry_writes(self):
        result = self.run_steps(
            "Resolve image tags and cache", GITHUB_EVENT_NAME="pull_request",
            GITHUB_REF="refs/pull/1104/merge", GITHUB_HEAD_REF="fork/feature",
            PUSH_IMAGE="false",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.outputs()["push"], "false")
        self.assertEqual(self.outputs()["cache-to"], "")
        self.assertIn("head.repo.full_name == github.repository", JOBS["sign-and-publish"]["if"])
        self.assertIn("!cancelled()", JOBS["sign-and-publish"]["if"])
        self.assertIn("needs.build-push-image.result == 'success'", JOBS["sign-and-publish"]["if"])

    def test_legacy_tags_and_local_cache_are_preserved(self):
        for merged, expected in (
            ("false", ["1104", "custom-commit-tag", "feature-child", "0.2.2"]),
            ("true", ["custom-commit-tag", "stack-parent", "0.2.2"]),
        ):
            with self.subTest(merged=merged):
                result = self.run_steps(
                    "Resolve image tags and cache", SIGN_AND_PUBLISH="false",
                    REGISTRY_CACHE="false", GITHUB_EVENT_NAME="pull_request",
                    GITHUB_HEAD_REF="feature/child", MERGED=merged,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                output = self.outputs()
                self.assertEqual(output["tags"].splitlines(), [IMAGE + ":" + tag for tag in expected])
                self.assertEqual(output["cache-from"], "type=local,src=/tmp/.buildx-cache")
                self.assertEqual(output["cache-to"], "type=local,mode=max,dest=/tmp/.buildx-cache-new")
        inputs = CONFIG["on"]["workflow_call"]["inputs"]
        self.assertEqual(inputs["sign-and-publish"]["default"], "false")

    def test_sign_verify_and_promote_the_same_digest(self):
        result = self.run_steps("Sign and verify the build digest", "Publish signed main image")
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.calls.read_text().splitlines()
        for prefix in ("cosign sign ", "cosign verify ", "docker buildx imagetools create "):
            call = next(line for line in calls if line.startswith(prefix))
            self.assertEqual(call.split()[-1], IMAGE + "@" + DIGEST)

    def test_signing_verification_retries_delayed_registry_visibility(self):
        result = self.run_steps(
            "Sign and verify the build digest",
            COSIGN_VERIFY_SUCCEEDS_ON="3",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.calls.read_text().splitlines()
        self.assertEqual(sum(call.startswith("cosign verify ") for call in calls), 3)
        self.assertIn("Verifying signature (attempt 3/5)", result.stdout)

    def test_signing_verification_or_missing_digest_failure_stops_publication(self):
        for options in ({"COSIGN_FAIL": "sign"}, {"COSIGN_FAIL": "verify"}, {"IMAGE_DIGEST": ""}):
            with self.subTest(options=options):
                result = self.run_steps("Sign and verify the build digest", "Publish signed main image", **options)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("docker", self.calls.read_text())
                if options.get("COSIGN_FAIL") == "verify":
                    calls = self.calls.read_text().splitlines()
                    self.assertEqual(
                        sum(call.startswith("cosign verify ") for call in calls),
                        5,
                    )

    def test_older_build_finishing_last_cannot_move_main_backwards(self):
        current = self.run_steps("Publish signed main image")
        self.assertEqual(current.returncode, 0, current.stderr)
        self.assertIn(IMAGE + ":main", self.calls.read_text())
        previous = self.run_steps("Publish signed main image", GITHUB_RUN_ID="100")
        self.assertEqual(previous.returncode, 0, previous.stderr)
        self.assertNotIn("docker", self.calls.read_text())
        self.assertEqual(JOBS["sign-and-publish"]["concurrency"]["queue"], "max")

    def test_automatic_cleanup_is_only_available_to_legacy_callers(self):
        cleanup = JOBS["remove-old-image"]
        self.assertEqual(cleanup["if"], "${{ !inputs.sign-and-publish }}")
        self.assertEqual(cleanup["needs"], "build-push-image")

    def test_unknown_latest_run_or_wrong_published_digest_fails(self):
        for latest in ("", "null", "unknown"):
            with self.subTest(latest=latest):
                result = self.run_steps("Publish signed main image", LATEST_RUN=latest)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("docker", self.calls.read_text())
        result = self.run_steps("Publish signed main image", PUBLISHED_MANIFEST='{"schemaVersion":1}')
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
