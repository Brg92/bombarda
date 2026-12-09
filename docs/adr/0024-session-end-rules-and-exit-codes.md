# ADR-0024 — Session end rules and exit codes

- **Status:** Accepted
- **Amended by:** ADR-0026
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

Code `3` means: inconclusive — the session ended before using its active-time budget for a reason other than a finding, an error, a signal or `EXHAUSTED` (for example: the app never reaches a stable screen, the session ends as `CRASH_LOOP` with no crash or ANR recorded, or the recovery allowance is exhausted). The report states the reason; on Android 11+ it includes the process exit reason from `exit-info`.

A session ending as `EXHAUSTED` (every available vector and target tried before the budget is used) is a completed run: it exits `0` or `1` by its findings, never `3`.

How this reads with the rules above:
- exhausting the recovery allowance does not end a session by itself: recovery is then charged to the budget, so the budget is not all used for testing, and the run is inconclusive unless it ends as `EXHAUSTED`;
- a crash loop with no crash or ANR is inconclusive also when the final cold start finds it, whether the session was ending on time or on exhaustion: it then ends as `CRASH_LOOP`;
- the exit reason comes from `exit-info` (spike S-03) when there is a record of it.

When several codes could apply, the order is: signal, error, findings, inconclusive, `0`. All three signals go through `TEARDOWN` before the process exits. A degraded run, which lost its LLM and finished without it, exits by its findings and prints a warning.

## Consequences
- Amends ADR-0010: recovery time is a further interval outside `--duration`, limited by the allowance, so the wall-clock time of a run stays bounded.
- Clarifies specification §3 (`--ci`), and the same rule in ADR-0015: `1` still means a crash or ANR. Non-fatal exceptions and StrictMode violations are not findings for the exit code (ADR-0020).
- Callers see the conventional status of a signal, and the device is restored first.
- A crash loop at startup exits `1`, not `3`, although it ends before any active time: a recorded crash is a result.
- A clean run can pass well before its budget, for example in `--blind` once every vector is spent.
- A CI job must treat `3` as not passed.
- Partial results are shown also after an error or a signal.
- A session that ends on time or exhaustion lasts a few seconds longer, for the final cold start.
- Clearing data after a crash loop destroys the state that caused it; the evidence must be collected first.
