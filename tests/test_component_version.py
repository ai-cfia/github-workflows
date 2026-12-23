"""Run the action's command against disposable PR histories."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ACTION = Path(__file__).resolve().parents[1] / "actions/check-component-version"
STEP = yaml.safe_load((ACTION / "action.yml").read_text())["runs"]["steps"][-1]


def backend(version, locked=None):
    return {
        "backend/pyproject.toml": f'[project]\nname = "app"\nversion = "{version}"\n',
        "backend/uv.lock": (
            '[[package]]\nname = "dependency"\nversion = "99.0.0"\n'
            '[[package]]\nname = "app"\nsource = { editable = "." }\n'
            f'version = "{locked or version}"\n'
        ),
    }


def frontend(version, top=None, root=None):
    lock = {"version": top or version, "packages": {"": {"version": root or version}}}
    return {
        "frontend/package.json": json.dumps({"version": version}),
        "frontend/package-lock.json": json.dumps(lock),
    }


class VersionCheckTests(unittest.TestCase):
    def setUp(self):
        self.repo = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.git("init", "-q", "--initial-branch=main")
        self.git("config", "user.name", "Version test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.commit(
            backend("0.2.9") | frontend("0.1.0") | {"backend/docs/old.md": "Move"}
        )
        self.git("switch", "-qc", "pr")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True).strip()

    def commit(self, files=None):
        for path, content in (files or {}).items():
            file = self.repo / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content)
        self.git("add", "-A")
        self.git("commit", "-qm", "Fixture")
        self.git("update-ref", "refs/remotes/origin/main", "main")

    def check(self, component, code, message, *, shared="", base="main", head="pr"):
        # Supply runner inputs. Let action.yml choose which refs reach the checker.
        sha = self.git("rev-parse", head) if head else ""
        context = {
            "${{ inputs.component }}": component,
            "${{ inputs.shared-paths }}": shared,
            "${{ github.event.pull_request.head.sha }}": sha,
        }
        env = dict(os.environ, GITHUB_ACTION_PATH=str(ACTION), GITHUB_BASE_REF=base)
        env.update({key: context[value] for key, value in STEP["env"].items()})
        result = subprocess.run(
            ["bash", "-ec", STEP["run"]],
            cwd=self.repo,
            env=env,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.assertEqual(result.returncode, code, result.stdout)
        self.assertIn(message, result.stdout)

    def test_full_pr_includes_generated_files_and_ignores_root_docs(self):
        self.commit({"README.md": "Unrelated"})
        for component in ("backend", "frontend"):
            self.check(component, 0, "unaffected")
        self.commit({"frontend/src/api/client.gen.ts": "generated"})
        self.commit({"README.md": "Follow-up"})
        self.check("frontend", 1, "Increase frontend/package.json")
        self.check("backend", 0, "unaffected")

    def test_move_counts_for_both_components(self):
        self.git("mv", "backend/docs/old.md", "frontend/new.md")
        self.commit()
        for component in ("backend", "frontend"):
            self.check(component, 1, f"Increase {component}/")
        self.commit(backend("0.3.0") | frontend("1.0.0"))
        self.check("backend", 0, "to 0.3.0")
        self.check("frontend", 0, "to 1.0.0")

    def test_deleted_doc_and_lock_only_change(self):
        self.git("rm", "backend/docs/old.md")
        self.commit({"frontend/package-lock.json": "{}"})
        for component in ("backend", "frontend"):
            self.check(component, 1, f"Increase {component}/")

    def test_shared_paths_are_literal_and_component_specific(self):
        script = "scripts/generate-openapi-client.sh"
        self.commit({script: "generate", "api-old/data.txt": "unrelated"})
        self.check("frontend", 1, script, shared=f"docker-compose.yml\n{script}")
        self.check("backend", 0, "unaffected", shared="api/\nscripts/*")
        self.commit({"api/schema.json": "{}", "docker-compose.yml": "services: {}"})
        self.check("backend", 1, "Increase", shared="api/")
        self.check(
            "frontend",
            1,
            "docker-compose.yml changed",
            shared=" docker-compose.yml  \n",
        )

    def test_versions_must_be_stable_and_strictly_greater(self):
        invalid = ("0.2", "0.02.10", "0.2.10.5", "0.2.10-rc", "0.2.10+a", "0.2.10\n")
        for value in invalid:
            with self.subTest(value=value):
                self.commit(frontend(value))
                self.check("frontend", 1, "MAJOR.MINOR.PATCH")
        self.commit(backend("0.2.8"))
        self.check("backend", 1, "above refs/remotes/origin/main version 0.2.9")

    def test_application_lock_entries(self):
        self.commit(backend("0.2.10", locked="0.2.9"))
        self.check("backend", 1, "Update backend/uv.lock")
        for top, root in (("0.1.0", "0.1.1"), ("0.1.1", "0.1.0")):
            self.commit(frontend("0.1.1", top, root))
            self.check("frontend", 1, "Update frontend/package-lock.json")
        self.git("rm", "backend/uv.lock", "frontend/package-lock.json")
        self.commit()
        self.check("backend", 1, "backend/uv.lock")
        self.check("frontend", 1, "frontend/package-lock.json")

    def test_missing_version_manifest_or_ref(self):
        self.commit({"frontend/package.json": "{}"})
        self.check("frontend", 1, "MAJOR.MINOR.PATCH")
        self.git("rm", "frontend/package.json")
        self.commit()
        self.check("frontend", 1, "frontend/package.json")
        self.check("frontend", 1, "invalid-target", base="invalid-target")
        self.check("frontend", 1, "merge-base", head="")

    def test_uses_pr_head_even_when_target_is_checked_out(self):
        self.commit(backend("0.2.10"))
        self.git("switch", "-q", "main")
        self.check("backend", 0, "to 0.2.10")
        self.commit(backend("invalid"))
        self.check("backend", 1, "Target backend/pyproject.toml")

    def test_competing_bump_before_and_after_rebase(self):
        self.git("tag", "app-v0.2.9")
        self.commit({"backend/tests/test_app.py": "assert True"})
        self.check("backend", 1, "Increase backend/pyproject.toml")
        self.check("frontend", 0, "unaffected")
        self.commit(backend("0.2.10"))
        self.check("backend", 0, "from 0.2.9 to 0.2.10")
        self.git("switch", "-q", "main")
        self.commit(backend("0.2.10") | {"backend/other.py": "other PR"})
        self.git("switch", "-q", "pr")
        self.check("backend", 1, "main version 0.2.10")
        self.git("rebase", "-q", "main")
        self.check("backend", 1, "main version 0.2.10")
        self.commit(backend("0.2.11"))
        self.check("backend", 0, "to 0.2.11")
