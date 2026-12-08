# ADR-0024 — Session end rules and exit codes

- **Status:** Accepted
- **Date:** 2026-12-08
- **Originating open decision:** D-23

## Context
The session state machine ([07-state-machine.md](../07-state-machine.md)) needs to know when a session ends and what it reports, and the existing documents leave this open:
- ADR-0010 excludes setup and teardown from `--duration` but says nothing about relaunching the app in the middle of a session, which on a very unstable app can take far longer than the chaos itself;
- ADR-0020 defines a crash loop, but an app can also fail to come back without crashing;
- state corrupted during a run (catalog BOOT-01) shows only at the next launch, which may never happen;
- the device can disappear during a run;
- specification §3 gives `--ci` exit code `1` on a crash or ANR, so a run that failed, was interrupted or never exercised the app would pass;
- `--wipe` could keep a session going after a crash loop.

## Options considered
1. **Explicit end rules, a bounded run and distinct exit codes** — predictable for users and CI; more rules in the state machine.
2. **The existing documents read as they are** — recovery either unbounded or silently eating the chaos budget, no final check, exit codes `0` and `1` only; simpler, but a failed run can pass in CI.

## Decision
A session has a bounded duration, ends for a stated reason and, with `--ci`, reports it through its exit code:

- **Recovery time:** relaunches after the first stable screen are outside the active budget, up to a recovery allowance equal to `--duration`; beyond the allowance they count toward the budget.
- **Recovery limit:** after 3 consecutive launches without a stable screen the session ends as a crash loop (`CRASH_LOOP`), as it does for the crash loop of ADR-0020.
- **Final cold start:** a session that would end because its time is up or nothing is left to try first stops the app and launches it once more, outside the budget and the allowance. If that launch fails, the ordinary recovery rules apply, so a crash loop is confirmed and reported.
- **Device loss:** it ends the session (`ERROR`) with a partial report of what was collected; there is no wait for the device to return.
- **`--wipe`:** the first crash loop of a session clears the app data and the session continues; the next one ends it.
- **Exit codes:**

| Code | Meaning |
|---|---|
| `0` | no findings |
| `1` | findings: at least one crash or ANR |
| `2` | tool or configuration error |
| `3` | inconclusive |
| `128 + n` | interrupted by signal `n`: `SIGHUP` 129, `SIGINT` (Ctrl-C) 130, `SIGTERM` 143 |

A run is **inconclusive** when no crash or ANR was recorded and either the app never reached a stable screen or the session ended with zero active time. The report states why; on Android 11 and later it includes the process exit reason from `exit-info` (spike S-03), when there is one.

When several codes could apply, the order is: signal, error, findings, inconclusive, `0`. All three signals go through `TEARDOWN` before the process exits. A degraded run, which lost its LLM and finished without it, exits by its findings and prints a warning.

## Consequences
- Amends ADR-0010: recovery time is a further interval outside `--duration`, limited by the allowance, so the wall-clock time of a run stays bounded.
- Clarifies specification §3 (`--ci`), and the same rule in ADR-0015: `1` still means a crash or ANR. Non-fatal exceptions and StrictMode violations are not findings for the exit code (ADR-0020).
- Callers see the conventional status of a signal, and the device is restored first.
- A crash loop at startup exits `1`, not `3`, although its active time is zero: a recorded crash is a result.
- A CI job must treat `3` as not passed: nothing was shown about the app.
- Partial results are shown also after an error or a signal.
- A session that ends on time or exhaustion lasts a few seconds longer, for the final cold start.
- Clearing data after a crash loop destroys the state that caused it; the evidence must be collected first.
