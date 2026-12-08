# ADR-0010 — Session duration counts active time only

- **Status:** Accepted
- **Amended by:** ADR-0024
- **Date:** 2026-12-08
- **Originating open decision:** D-06

## Context
§3.A describes the `light` profile as lasting "3–5 minutes", while the flag table sets the `--duration` default to 3 for `light`. The specification does not say whether installation, static analysis, app launch and device restore are counted.

## Options considered
1. **Fixed active time, setup excluded** — the timer covers exploration and chaos only; installation, static analysis, launch and teardown are excluded. "3–5 minutes" then describes total wall-clock time.
2. **Elastic 3–5 minutes** — extend while the LLM still finds new screens; unpredictable duration, awkward in CI, harder to test.
3. **Fixed 5 minutes** — lengthens the quick check with no clear benefit.

## Decision
`--duration` always measures the **active session** only (LLM exploration and chaos), with defaults of 3 minutes for `light` and 30 for `maxima`; setup and teardown are excluded and reported separately.

## Consequences
- Resolves the §3.A wording without editing the specification: the two figures measure different things.
- The same rule applies to every combination of intensity and navigation (ADR-0004), including `--blind`.
- The end-of-run summary shows active time, setup time and total wall-clock time.
