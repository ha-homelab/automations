# Choosing CI runners

`CI_RUNNER_MODE` is an explicit repository Actions variable. Set it to
`self-hosted` to use a temporary ARC runner, or `github` to spend the
repository owner’s GitHub-hosted allowance. The legacy `k3s` value is also
accepted. An unset mode uses GitHub-hosted. There is no automatic billing
detection or retry onto a different executor.

```sh
gh variable set CI_RUNNER_MODE --repo OWNER/REPOSITORY --body self-hosted
# Switch back for subsequent jobs:
gh variable set CI_RUNNER_MODE --repo OWNER/REPOSITORY --body github
```

Before selecting self-hosted, the platform operator provisions the repository’s
ARC scale set and sets `CI_RUNNER_LABELS` to its JSON label array, for example
`["private-<repository-hash>-ci"]`. Metadata jobs use a separate
`CI_RUNNER_AUTOMATION_LABELS` scale set. Missing labels deliberately queue against
`private-runner-not-configured`; they never select a broad legacy runner pool.
Do not set the labels to `self-hosted`, a static runner, or another repository’s
pool. Invalid JSON fails workflow evaluation.

ARC keeps zero idle worker pods. A queued job creates one temporary runner;
after all steps, uploads and post-job hooks finish, ARC removes it. Different
jobs do not share a workspace or a persistent registration. Logs remain in
GitHub; files needed after the job must be uploaded as artifacts. The ARC
controller and listener remain running to receive the next job.

Changing the variable affects newly scheduled jobs, not jobs already assigned
or running. Cancel an unwanted queued run and start a new one. Public execution
always uses GitHub-hosted; private pull requests from forks are rejected. Before
making this repository public, revoke its ARC registration/access as well: a
workflow condition is not an authorization boundary.

The retired static `private-ci` and `private-metadata` Deployments must remain
disabled. The k3s self-healing repository retains a Pod admission guard for their
old namespaces. Reapplying historical manifests is not a rollback procedure.

The CI pool must support Linux and isolated Docker for Home Assistant runtime
tests. No Home Assistant production credentials, host Docker socket, cluster
service account token, or LAN access is needed by these tests.

## Manual profile acceptance

The main-only `Runner smoke` workflow exercises one repository-scoped profile
at a time. It follows `CI_RUNNER_MODE`; it never changes that variable. Both
`ci` and `automation` require native Linux x64, non-root job code, the expected
GitHub/self-hosted environment, and bounded Docker execution. Self-hosted x64
workers must identify the gVisor sandbox. Missing profile labels never fall back
to another private pool. The workflow checks out no source and receives no PAT,
application secret or cluster credentials.

```sh
gh workflow run runner-smoke.yml --repo ha-homelab/automations --ref main -f profile=ci
# Wait for completion and worker deletion before checking the second profile:
gh workflow run runner-smoke.yml --repo ha-homelab/automations --ref main -f profile=automation
```

An `always()` upload step delivers `runner-smoke-RUN_ID-ATTEMPT/runner-smoke.json`
with the allocated runner name, run ID, selected mode/profile, tool versions and
check result; it contains no repository files or environment dump. Download the
artifact with `gh run download RUN_ID --repo ha-homelab/automations`. Use the local
cluster context to observe that exact runner pod disappear after final job
processing; a successful artifact alone does not prove pod deletion. A hard
runner/node failure before upload can prevent delivery and must remain a failed
acceptance result. Keep downloaded evidence local rather than committing it.

Smoke artifacts also record the job UID and kernel, Docker daemon OS and architecture, the pinned container image, enforced container limits, and the container exit code. This allows the external acceptance observer to verify the actual sandbox and bounded Docker execution before confirming pod and runner-registration cleanup.

The Home Assistant runtime job allows 60 minutes on private ephemeral workers, including a fresh image download and vfs unpack for every worker. GitHub-hosted keeps its 30-minute budget. Workers do not share a persistent Docker cache; the longer deadline preserves that isolation.

## Shared auto-merge workflow pin

`.github/workflows/auto-merge.yml` calls
`victron-venus/venus-os-ci-toolkit/.github/workflows/auto-merge.yml` at an
immutable commit. `.github/scripts/test_renovate_merge_base.py` reads that
revision from the caller's `uses:` line and refuses to run unless the commit has
a recorded SHA-256 in its `PINNED_SOURCE_HASHES` map, so the regression test can
never exercise a revision this repository does not run.

When bumping the pin, change the `uses:` line and, in the same commit, add the
new commit and the SHA-256 of the upstream workflow file at that commit to
`PINNED_SOURCE_HASHES`:

```sh
git -C "$TOOLKIT" show "$COMMIT:.github/workflows/auto-merge.yml" | shasum -a 256
```
