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
