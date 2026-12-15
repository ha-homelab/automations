# Runner selection

This private repository selects its compute with repository Actions variables. Nothing in the tree named a runner, which is how a deleted scale set could go unnoticed: the repository kept queueing jobs that no machine could ever pick up. The variables are `CI_RUNNER_MODE`, `CI_RUNNER_LABELS` and `CI_RUNNER_AUTOMATION_LABELS`.

## Current route

`CI_RUNNER_LABELS` and `CI_RUNNER_AUTOMATION_LABELS` are `["runcloud-standard-4"]`. The `private-f5f7c883a073-ci` and `private-f5f7c883a073-automation` scale sets were deleted with the `arc-private-ci` namespace on 2026-12-14; `private-9f95fd05bbfc-arm64` (`arc-private-arm64`) and `private-562022016361-lan` (`arc-private-lan`) are the only surviving private scale sets. `self-hosted` mode therefore resolves to the run.cloud tier, which the ladder places after GitHub-hosted. A label that names no runner does not fail a job, it queues it, so this record and the repository variables must move together.

Change this section in the same pull request that changes the variables; GitHub-hosted remains the first tier and run.cloud the one after it.
