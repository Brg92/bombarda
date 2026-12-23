# ADR-0060 — Advisories with no fixed release

- **Status:** Accepted
- **Date:** 2026-12-23
- **Originating open decision:** D-58

## Context
The `pip-audit` job fails on any advisory against a locked runtime dependency ([ADR-0017](0017-ci-pipeline.md)), and it is a required check. An advisory can be published before a release fixes it, and then no change to `uv.lock` clears it: every pull request is blocked by code that the project neither wrote nor can update. This first happened with CVE-2026-137940 in Pillow (a hardware exception in `ImageMath`), whose newest release, 13.0.0, is affected.

## Options considered
1. **Wait for a fixed release** — nothing to maintain; no pull request can be merged for an unknown time.
2. **Ignore advisories one by one, under conditions** — the check keeps running for everything else; each entry must be listed and removed by hand.
3. **Make the job optional** — never blocks; new advisories that do matter would be missed.

## Decision
Option 2: an advisory is ignored, with `--ignore-vuln` and its single identifier, only when all of these hold: the dependency is transitive, no release fixes the advisory, and Bombarda cannot reach the affected code. Each one has a comment at the flag in `.github/workflows/ci.yml` and a row below.

| Advisory | Package | Why it cannot be reached | Review trigger |
|---|---|---|---|
| CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9) | `pillow` 13.0.0, through `adbutils` | Neither Bombarda nor `adbutils` uses `ImageMath` | A fixed Pillow release, or a first use of Pillow by Bombarda or by a new dependency |

## Consequences
- The update that brings the fixed Pillow release, expected from Dependabot, removes the flag, its comment and the row. `pip-audit` does not fail on an ignore that is no longer needed, so the reviewer of that update has to do it.
- A change that brings the affected code within reach has to remove the ignore or wait for a fix.
- An advisory in a direct dependency, or one that has a fix, is not covered by this decision.
