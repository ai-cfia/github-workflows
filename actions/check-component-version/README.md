# Check a component version

This [action](action.yml) checks the full pull request for changes to the
selected component (`backend/` or `frontend/`). Use `shared-paths` to include
other files or directories, one per line.

If any of those paths change, choose a stable `MAJOR.MINOR.PATCH` version
higher than the one on the current target branch and update the lockfile.
Unaffected components pass without a version bump.

- For the backend, match the application's entry in `backend/uv.lock` to the
  version in `backend/pyproject.toml`.
- For the frontend, match both `version` and `packages[""].version` in
  `frontend/package-lock.json` to the version in `frontend/package.json`.

## Usage

Use separate frontend and backend workflows. Replace `<reviewed-sha>` with
the full commit SHA of the reviewed action. For the frontend, change the
job ID to `frontend-version` and set `component` to `frontend`.

```yaml
on:
  pull_request:
    types: [opened, synchronize, reopened, edited]
permissions:
  contents: read
jobs:
  backend-version:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v6
        with:
          fetch-depth: 0
          persist-credentials: false
      - uses: ai-cfia/github-workflows/actions/check-component-version@<reviewed-sha>
        with:
          component: backend
          # Code owners maintain the shared paths that affect this component.
          shared-paths: |
            docker-compose.yml
```

Include `edited` so changing the target branch reruns the check. Omit
workflow-level path filters so unaffected components can report success.
Require both checks and up-to-date branches before merging.
