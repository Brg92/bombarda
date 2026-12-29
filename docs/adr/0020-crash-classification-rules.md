# ADR-0020 — Crash classification rules

- **Status:** Accepted
- **Amended by:** ADR-0062
- **Date:** 2026-12-08
- **Originating open decision:** D-20

## Context
ADR-0015 defines four severity levels but cannot be applied automatically as written:
- "crash during app startup" is undefined: the catalog's LOW-01 and LOW-02 happen at app start yet are LOW, LIFE-02 restarts the process yet is HIGH, and Intent fuzzing may start the process;
- the HIGH user flow is listed as "tap, text, rotation, network", but WIN-01 (back), LIFE-02 (background, process kill) and PERM-01 (permission revocation) are HIGH too;
- several criteria can match the same crash and no order is given;
- "crash loop" has no threshold.

## Options considered
1. **Ordered rules over a few recorded facts** — deterministic and testable as a pure function; the definitions are heuristics that real runs may correct.
2. **Keep ADR-0015 as the only text and decide in code** — no new document, but the rules would live only in the classifier and the catalog would have no reference to check them against.

## Decision
Severity is assigned by the first matching rule below, using three facts about each occurrence: its trigger, whether it happened during startup, and whether the app is in a crash loop.

| # | Condition | Severity |
|---|---|---|
| 1 | Non-fatal logged exception or StrictMode violation | LOW |
| 2 | Native crash | CRITICAL |
| 3 | ANR | MEDIUM |
| 4 | Crash loop, or crash during startup | CRITICAL |
| 5 | Triggered by an external Intent | MEDIUM |
| 6 | Otherwise (user flow, or unknown trigger) | HIGH |

- **Startup:** the last command is a plain app launch and the app crashed before showing a stable screen. A process started by an Intent, or restored after a kill, is not a startup.
- **External Intent:** the last command before the crash sent an Intent or deep link.
- **User flow:** the last command before the crash is any other command, including tap, text input, rotation, network change, back, background, process kill and permission revocation.
- **Crash loop:** two consecutive launches crash with no other input.
- A deduplicated crash takes the highest severity of its occurrences.

## Consequences
- Amends ADR-0015: its levels stay, and its criteria are read through these definitions and this order.
- Taking the highest severity of the occurrences implements "reachable **only** through a malformed Intent": one occurrence reached by a user flow raises the crash to HIGH.
- An ANR during startup is MEDIUM; this is revisited after the first end-to-end runs.
- Non-fatal exceptions and StrictMode violations are neither crashes nor ANRs, so they do not change the `--ci` exit code.
- Deduplication must keep every occurrence's facts instead of discarding duplicates.
- "Stable screen" relies on UI capture, which arrives in M4; the signal used before that is chosen with the M3 sentinel work.
