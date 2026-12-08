# ADR-0021 — Masking known secrets in captured data

- **Status:** Accepted
- **Amended by:** ADR-0025
- **Date:** 2026-12-08
- **Originating open decision:** D-21

## Context
ADR-0014 promises that real credential values never reach logs, reports or the LLM, and covers the way in: the LLM sees placeholders and the device adapter substitutes them. It does not cover the way back. A typed username can reappear in the next UI tree, in a screenshot or in the app's logs. The redaction of ADR-0013 does not close the gap: it is off for local models and a plain username matches none of its patterns.

## Options considered
1. **Mask the exact configured values in all captured text, for every model** — deterministic, no false negatives for values shown verbatim; misses transformed values and needs a separate rule for screenshots.
2. **Rely on ADR-0013 redaction** — nothing new to build, but it does not apply to local models or to arbitrary usernames, and reports would still contain the values.
3. **Mask only what is sent to the LLM** — protects the model input, but reports and logs would still leak.

## Decision
Every captured text is masked with the exact configured secret values, for every model, and no screenshot of a screen that shows a secret value or contains a password field is ever used.

## Consequences
- Amends ADR-0014: its promise now also covers data read back from the device.
- "Captured text" includes UI tree text and descriptions, log excerpts, crash reports, exception messages and command error details. Each value is replaced by its placeholder, before the text leaves the adapter that captured it.
- Screenshots of such screens are neither sent to a model nor stored in a report.
- This narrows the screenshot fallback of ADR-0016: a login screen with a password field and an uninformative tree gets no screenshot.
- Redaction for cloud providers (ADR-0013) stays, and runs on top of masking.
- Known limits: values the app transforms, truncates or splits are not matched; a value drawn on a screen with no readable tree cannot be detected; very short values may mask unrelated text.
- Port contract tests check that no captured text contains a configured value.
