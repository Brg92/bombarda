# ADR-0007 — Test target app lives in this repository

- **Status:** Accepted
- **Amended by:** ADR-0046
- **Date:** 2026-12-08
- **Originating open decision:** D-12

## Context
Every milestone from M3 on is verified against an Android app built to crash in known, catalogued ways (work plan §4, backlog M0-3). The app must evolve together with the attack vectors that are supposed to find its crashes.

## Options considered
1. **Same repository, `fixtures/dummy-app/`** — tool and app change in the same PR; CI builds and uses the app directly; prebuilt APKs can be attached to releases. The repository becomes mixed Python + Kotlin/Gradle.
2. **Separate repository** — one toolchain per repository, but two PRs and a version pin for every new attack vector.
3. **Known-unstable open source apps** — no app to write, but unknown crash catalog and non-deterministic tests; useful only as a field complement.

## Decision
The test target app is a Kotlin/Gradle project in `fixtures/dummy-app/`, with its crash catalog versioned next to it and prebuilt APKs published as release assets.

## Consequences
- **Deviation from the specification:** §7 does not list a `fixtures/` directory.
- Python tooling (ruff, pyright, pytest, coverage) excludes `fixtures/`; the app has its own build job, triggered only when `fixtures/dummy-app/` changes or for end-to-end runs.
- Every crash in the catalog has an ID, a trigger and the expected exception; end-to-end tests assert that Bombarda finds each one.
- Third-party open source apps may still be used for manual field testing, never as automated test oracles.
