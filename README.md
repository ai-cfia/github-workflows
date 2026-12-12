# AI-CFIA GitHub Workflows Repository

Welcome to the GitHub Workflows repository of AI-CFIA! This repository
contains various GitHub Actions workflows that assist in automating our
software development processes.

## Overview

This repository is dedicated to providing automated solutions and workflows for
various operations within our GitHub projects. It contains a collection of
reusable workflows for the CI/CD pipelines, testing, and other automated
processes within GitHub Actions.

Each workflow has an associated documentation file that explains its
purpose, usage, and any required secrets or inputs. You can find these
files in the same directory as their corresponding workflow file.

## Workflow Documentation

Here are the available workflows and their associated documentation:

- [Reusable Docker Container
  Build](.github/workflows/workflow-build-container.md)
- [Reusable Docker Container Deployment to Google Cloud
  Run](.github/workflows/workflow-deploy-gcp.md)
- [Reusable Lint and Test Workflow for Node (React)
  Projects](.github/workflows/workflow-lint-test-node.md)
- [Reusable Lint and Test Workflow for Python
  Projects](.github/workflows/workflow-lint-test-python.md)
- [Reusable Workflow for Standardization
  Validation](.github/workflows/workflow-markdown-check.yml)
- [Reusable Build and Deploy to GitHub
  Pages](.github/workflows/workflow-gh-pages-deployment.md)
- [Reusable Vercel
  Deployment](.github/workflows/workflow-vercel-deployment.md)
- [Reusable Build
  and Push to GCR](.github/workflows/workflow-build-push-container-github-registry.md)
- [Reusable Container Build and Signed
  Publication](.github/workflows/workflow-build-push-container-github-registry-mono.md)

## Check a component version

Use separate frontend and backend workflows. Run
[this action](actions/check-component-version/action.yml) on `pull_request`
events, including `edited` so changing the target branch reruns the check.
Omit workflow-level path filters so unaffected components can report success.
Require both checks and up-to-date branches before merging.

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

List extra files or directories in `shared-paths`, one per line. If a PR
touches the component or a shared path, increase its stable
`MAJOR.MINOR.PATCH` above the version on the current target branch.
Match `backend/pyproject.toml` to the app entry in `backend/uv.lock`, or
`frontend/package.json` to both root versions in `frontend/package-lock.json`.

## Usage

To use these workflows in your project, you can call them using
`workflow_dispatch`. Here’s a basic example of how to call a workflow:

```yaml
name: <Workflow's purpose>

on:
  push:
    branches: [ main ]

jobs:
  my_job:
    uses: $OWNER/$REPO/.github/workflows/$WORKFLOW_FILE_NAME.yaml@$BRANCH
    secrets: inherit # required if the called workflow you uses secrets
    with: # to pass inputs to called workflow
        input: value
