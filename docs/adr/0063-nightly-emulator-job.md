# ADR-0063 — The nightly job on an Android emulator

- **Status:** Proposed
- **Date:** 2026-12-29
- **Originating open decision:** D-61

## Context
[ADR-0017](0017-ci-pipeline.md) asks for end-to-end runs on an Android emulator from M3, not blocking, nightly and on pull requests labelled `e2e`. The device tests are opt-in ([ADR-0061](0061-blind-end-to-end-test.md)) and CI runs none of them. The repository is public.

Facts checked on 2026-12-29:

- The standard Linux runner of a public repository has 4 vCPU, 16 GB of RAM and 14 GB of disk, and its use is free. GitHub states that Linux runners [support hardware acceleration for the Android SDK tools](https://docs.github.com/en/actions/reference/runners/github-hosted-runners).
- A job runs for [at most 6 hours](https://docs.github.com/en/actions/reference/limits).
- The scheduled workflows of a public repository are [disabled after 60 days without repository activity](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows).
- The [Android SDK licence](https://developer.android.com/sdk/terms) (27 July 2021) does not allow redistributing the SDK (3.4).

## Options considered
**Emulator:**
1. A GitHub-hosted runner with KVM enabled by a udev rule and [`ReactiveCircus/android-emulator-runner`](https://github.com/ReactiveCircus/android-emulator-runner) (Apache-2.0, maintained).
2. The same runner with our own `sdkmanager`, `avdmanager` and `emulator` steps: no third-party action, but code to keep in step with the SDK.
3. A self-hosted runner: refused, as a public repository would run the code of others on it.

## Decision
Option 1, in a workflow of its own, `e2e.yml`, which is not a required check and not part of `ci-ok`.

**a. Emulator.** `ubuntu-24.04` and the action at v2.38.0, pinned by commit SHA. Animations stay on, as on the emulators where the tests were measured. The action does not retry a boot, so the workflow runs it a second time only when the first ended before the tests started, which a marker file written by the test script tells. **No test is ever retried.**

**b. System image.** API 36, `google_apis`, x86_64. API 29 runs only when asked by hand: Android 10 is where INT-04 used to be lost ([ADR-0062](0062-crash-attribution-and-reissue.md)), so a regression there shows only then.

**c. Triggers.** Every night at 02:17 UTC, by hand (`workflow_dispatch`, with the API level), and on pull requests that carry the label `e2e`. Every later push to a labelled pull request runs again; adding another label starts nothing. The job reads the repository, uses no secret and never runs on `pull_request_target`. Concurrency is set on the job, so that a skipped run cancels none, and only runs of pull requests are cancelled by a newer one.

**d. What runs.** All of `tests/e2e/`, with the duration of ADR-0062, and the contracts `test_android_device_driver.py`, `test_android_apks_install.py` and `test_android_crash_sentinel.py`, with the `adb` of the SDK.

**e. Time.** One job. The first run has a limit of 60 minutes; the limit is then set from the measured time plus a margin. The limits of the tests are unchanged.

**f. Delays.** The test of the seeds prints the smallest and the largest delay from a blamed intent to its crash, and how many crashes appear to precede their intent. This covers the tests only: the summary of a run does not report them. It is a sample of two sessions of one minute, and a crash later than the 1 s of ADR-0062 can be blamed on a later intent and look short, so values near 1 s are the warning.

**g. Licences.** `sdkmanager` accepts the SDK licence in the job. Nothing of the SDK, the system image or the platform tools is committed, uploaded or kept in an Actions cache.

**h. Results.** The test output is always uploaded, the device log when the job fails, both kept for 5 days, with `actions/upload-artifact` pinned by commit SHA. The emulator holds no personal data. No issue or comment is opened.

## Consequences
- A change that breaks a device test is seen the next night, or before the merge with the label.
- The system image is downloaded at every run.
- After 60 days without activity the schedule has to be enabled again by hand.
- The dummy app is installed from the committed APK; building it in CI, planned by ADR-0017, stays open.
