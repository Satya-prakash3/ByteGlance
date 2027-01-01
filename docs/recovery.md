# Failure checks, troubleshooting, and rollback

## Reproduce failures safely

Use a separate branch for failure checks and a disposable VM or test account for install, upgrade, and uninstall checks. Record the commit, app version, OS, and steps that reproduce the problem.

| Scenario | How to check | Expected result |
| --- | --- | --- |
| Network disappears or changes | Disconnect and reconnect a test adapter or switch the monitored interface during a transfer. | Sampling resumes and stale counters do not produce a rate spike. |
| Metrics are unavailable | Open Info in a VM without battery or physical drive readings. | Available sections still render and missing data gets an unavailable message. |
| Settings survive restart | Change the theme, opacity, or interface, then quit and reopen. | The selected values are restored. |
| Installer upgrade breaks | In a VM, install the previous release, set some preferences, and install the candidate. | The candidate launches with the expected preferences and version. |
| Release metadata drifts | Change the version locally on a temporary branch and run the metadata check before regenerating. | The check fails and identifies the generator to run. |

## Diagnose common failures

- **Lockfile or metadata mismatch.** Follow [Prepare the release](releases.md#prepare-the-release). Check whether dependencies changed before committing a lockfile diff.
- **Qt import fails under Wine.** Check the Wine runtime and prefix described in the [Windows build guide](build.md#build-windows-packages-from-linux).
- **Stale installer launches.** Confirm the package version, build output path, and the version shown in Info on the installed copy. Build from the expected commit and test with a fresh VM if the result is unclear.
- **Launch fails after an upgrade.** Capture any terminal output and check the OS requirements. Back up per-user settings before attempting recovery.

## Roll back

1. For a candidate that has not shipped, pause publication and keep the last verified installer available. Fix the failure or revert the offending commit on the release branch, then rebuild and repeat the release checks.
2. For an installed regression, quit Byte Glance and back up preferences before reinstalling the last known-good version from its original release. Follow the platform installer prompts and verify startup, preferences, and the Info label after reinstalling. Use a VM to verify the downgrade path first if the newer version changed stored settings.
3. For a published regression, document the affected version in the release notes and direct affected users to the verified prior build. Revert or fix the change on the shared branch, then prepare a new patch version with a new codename. Keep the original tag for traceability.
