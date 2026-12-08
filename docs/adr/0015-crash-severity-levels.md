# ADR-0015 — Crash severity levels

- **Status:** Accepted
- **Amended by:** ADR-0020
- **Date:** 2026-12-08
- **Originating open decision:** D-14

## Context
The report orders crashes by severity, and the severity classifier is the last handler of the forensic pipeline (M6-4). Criteria must be objective so they can be applied automatically.

## Options considered
1. **Four levels with objective criteria**, excluding conditions Bombarda cannot detect reliably.
2. **The initial proposal as written**, including "data loss" as a critical criterion — not detectable automatically.

## Decision
Crashes are classified into four levels:

| Level | Objective criterion |
|---|---|
| **CRITICAL** | Native crash (tombstone), crash during app startup, or crash loop on restart without input |
| **HIGH** | Fatal Java/Kotlin exception reached through a normal user flow (tap, text, rotation, network) |
| **MEDIUM** | ANR, or a crash reachable only through a malformed Intent to an exported component |
| **LOW** | Non-fatal logged exceptions, StrictMode violations |

## Consequences
- "Data loss" is not an automatic criterion; it can be added as a manual annotation in the report.
- Malformed-Intent crashes are MEDIUM for stability purposes; they may be raised to HIGH when the security scanner phase starts.
- `--ci` keeps the specification's behavior: exit code `1` on any crash or ANR. A severity threshold (`--fail-on <level>`) is a possible future option.
- The criteria are revisited after the first end-to-end runs on the test target app.
