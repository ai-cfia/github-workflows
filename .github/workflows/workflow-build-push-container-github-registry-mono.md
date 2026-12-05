# Build and publish a container image

`workflow-build-push-container-github-registry-mono.yml` builds images for
GitHub Container Registry. Set `sign-and-publish: true` to opt in to signing
and verified publication. Existing callers keep the legacy behavior by default.

For signed publishing, call the workflow on pull requests and pushes to `main`,
with path filters covering the files that affect the image. PR builds from the
same repository publish and sign preview tags for the actual GitHub SHA, release
version, PR number and sanitized branch name. The `main` tag is reserved for
verified publication. Fork PRs build without pushing or signing.

On a `main` push, the workflow signs and verifies the exact build digest before
promoting it to `:main`. A per-image queue and a check for the latest relevant
caller run prevent an older run from replacing a newer publication. Path filters
on the calling workflow determine which pushes are relevant.

## Example caller

```yaml
name: Export image
on:
  push:
    branches: [main]
    paths: ['mlops/export/**']
  pull_request:
    paths: ['mlops/export/**']

permissions:
  actions: read
  contents: read
  packages: write
  id-token: write

jobs:
  image:
    uses: ai-cfia/github-workflows/.github/workflows/workflow-build-push-container-github-registry-mono.yml@main
    with:
      working-directory: mlops/export
      container-name: nachet-export
      registry: ghcr.io/ai-cfia
      tag: ${{ github.sha }}
      release-version: '0.2.2'
      platforms: linux/amd64
      registry-cache: true
      sign-and-publish: true
```

The Docker build context defaults to `working-directory`. Use
`dockerfile-folder-path` to change the context, `dockerfile-path` for a
Dockerfile path relative to the repository root, and `target` for a named build
stage. Set these only when the image needs them. The default platforms are
`linux/amd64,linux/arm64`; MLOps callers select `linux/amd64`. The registry
cache uses separate PR and merged cache tags for `linux/amd64` builds.

The default local Buildx cache remains in use when `registry-cache` is false.
Frontend and backend SBOM jobs still run when `working-directory` contains
`frontend` or `backend`. Signed publishing does not automatically delete old
images. Legacy callers retain the existing cleanup and `USER` / `USER_TOKEN`
credentials.

Merge the shared workflow before merging callers that use the new inputs at
`@main`. Let the caller's existing image publishing runs finish before cutover.
Avoid rerunning the old publishers afterward. They use the workflow from their
original revision and can still write `:main`. After the first new `main` build,
check that each deployment tag matches the signed build digest.

## Local checks

With Python and PyYAML 6.0.3 installed, run:

```bash
python -m unittest discover -s tests -p 'test_image_publishing.py' -v
```
