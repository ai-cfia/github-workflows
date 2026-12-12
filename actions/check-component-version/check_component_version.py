"""Check a changed component against the current PR target branch."""

import argparse
import json
import os
import subprocess
import tomllib

from semver import Version

MANIFEST = {"backend": "backend/pyproject.toml", "frontend": "frontend/package.json"}
LOCKFILE = {"backend": "backend/uv.lock", "frontend": "frontend/package-lock.json"}


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True, errors="surrogateescape")


def read_app(component: str, commit: str, label: str) -> tuple[dict, Version]:
    path = MANIFEST[component]
    contents = git("show", f"{commit}:{path}")
    try:
        if component == "backend":
            manifest = tomllib.loads(contents)["project"]
        else:
            manifest = json.loads(contents)
        value = manifest["version"]
        version = Version.parse(value)
        # Also reject suffixes and noncanonical spellings accepted by the parser.
        if str(version.finalize_version()) != value:
            raise ValueError(f"found {value!r}")
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(
            f"{label} {path} must use MAJOR.MINOR.PATCH: {error}"
        ) from error
    return manifest, version


def check_lockfile(component: str, head: str, manifest: dict) -> None:
    path = LOCKFILE[component]
    contents = git("show", f"{head}:{path}")
    try:
        if component == "backend":
            versions = [
                package.get("version")
                for package in tomllib.loads(contents)["package"]
                if package["name"] == manifest["name"]
                and package.get("source") == {"editable": "."}
            ]
            if len(versions) != 1:
                raise ValueError("expected one editable entry for the application")
        else:
            lock = json.loads(contents)
            versions = [lock["version"], lock["packages"][""]["version"]]
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError(
            f"Cannot read the application version from {path}: {error}"
        ) from error

    if any(value != manifest["version"] for value in versions):
        raise ValueError(
            f"Update {path} to match {MANIFEST[component]} version "
            f"{manifest['version']}; found {versions!r}"
        )


def check(component: str, target: str, head: str, shared_paths: list[str]) -> str:
    # Compare from the fork point. Count a move at both its old and new paths.
    start = git("merge-base", target, head).strip()
    changed = git(
        "--literal-pathspecs",
        "diff",
        "--no-renames",
        "--name-only",
        start,
        head,
        "--",
        component,
        *shared_paths,
    )
    if not changed:
        return f"{component} is unaffected"

    # Another PR may have bumped the version since the branches diverged.
    _, baseline = read_app(component, target, "Target")
    manifest, version = read_app(component, head, "PR")
    if version <= baseline:
        raise ValueError(
            f"{changed.splitlines()[0]} changed. Increase {MANIFEST[component]} "
            f"above {target} version {baseline}. PR version is {version}"
        )
    check_lockfile(component, head, manifest)
    return f"{component} version increases from {baseline} to {version}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("component", choices=MANIFEST)
    parser.add_argument("target")
    parser.add_argument("head")
    args = parser.parse_args()
    paths = os.environ.get("SHARED_PATHS", "").splitlines()
    shared = [path for path in map(str.strip, paths) if path]
    try:
        print(check(args.component, args.target, args.head, shared))
    except (ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{args.component} version check: {error}\n")
