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
- specification §3 gives `--ci` exit code `1` on a crash or ANR, so a run that failed or was interrupted would pass;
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
| `130` | interrupted by Ctrl-C |

An error or an interrupt takes precedence over findings. A degraded run, which lost its LLM and finished without it, exits by its findings and prints a warning.

## Consequences
- Amends ADR-0010: recovery time is a further interval outside `--duration`, limited by the allowance, so the wall-clock time of a run stays bounded.
- Clarifies specification §3 (`--ci`), and the same rule in ADR-0015: `1` still means a crash or ANR. Non-fatal exceptions and StrictMode violations are not findings for the exit code (ADR-0020).
- `SIGTERM` and `SIGHUP` end a session like Ctrl-C and use code `130`.
- Partial results are shown also when the code is `2` or `130`.
- A session that ends on time or exhaustion lasts a few seconds longer, for the final cold start.
- Clearing data after a crash loop destroys the state that caused it; the evidence must be collected first.
- Not decided here: the code of a run that ends as a crash loop with no crash or ANR recorded, because the app never stays running or cannot be launched. To be settled before `--ci` is implemented (M6-7).
