# ADR-0027 — Licenses of development-only dependencies

- **Status:** Accepted, amended by [ADR-0031](0031-runtime-dependency-licenses.md)
- **Date:** 2026-12-09
- **Originating open decision:** D-26

## Context
[ADR-0002](0002-apache-2-0-license.md) accepts permissive licenses (MIT, BSD, Apache-2.0, ISC, PSF) and sends LGPL and GPL dependencies to a case-by-case review. It does not say where weak, file-level copyleft licenses such as MPL-2.0 stand. The question came up with M1-2: the CI license check ([ADR-0017](0017-ci-pipeline.md)) found that `hypothesis`, the property-based testing library chosen in [ADR-0019](0019-testing-strategy.md), is under MPL-2.0.

What matters is how a dependency reaches users:
- A **runtime dependency** is installed with Bombarda (`pipx install`) and its code runs in the user's process. Its license shapes what Bombarda may be redistributed under.
- A **development-only dependency** (tests, linters, type checker, CI tooling) is installed from the `dev` dependency group by contributors and CI. It is never part of the published package, so its license puts no obligation on Bombarda's users and does not affect Bombarda's own license. MPL-2.0 applies per file and to modifications of the library's own files, not to the code that uses it.

## Options considered
1. **Weak copyleft accepted for development-only dependencies, after review, one entry per package and license** — keeps the best tool for the job where nothing is distributed; every exception is explicit and visible in review. Needs a rule for what "development-only" means.
2. **Permissive licenses only, everywhere** — simplest rule, but excludes `hypothesis` (ADR-0019) for a license that has no effect on a tool nobody receives, and pushes toward weaker alternatives.
3. **Allow MPL-2.0 for every dependency** — no per-package review, but runtime dependencies would then carry file-level obligations into redistributed builds without anyone deciding it.

## Decision
Weak (file-level) copyleft licenses such as MPL-2.0 are accepted for development-only dependencies that are never distributed with Bombarda, after review. Each accepted package has one entry in `REVIEWED` in `scripts/check_licenses.py`, keyed to its normalized name and to the one license accepted for it. Runtime dependencies keep the rules of ADR-0002.

- **Development-only** means: declared only in the `dev` dependency group of `pyproject.toml`, not in `[project] dependencies`, not imported by the code under `src/`, and not included in any built package.
- **Review:** a pull request that adds an entry states the package, its license, why it is development-only and why it is worth having. It is merged only with the maintainer's approval.
- **Keyed to the license:** if a later version changes the license, the entry no longer matches and the check fails until the package is reviewed again.
- **Scope:** weak copyleft only. Strong copyleft (GPL, AGPL, and LGPL, which ADR-0002 already reviews case by case) is not covered by this ADR, even for development-only dependencies.
- **First case:** `hypothesis`, MPL-2.0.

## Consequences
- Refines ADR-0002 for development-only dependencies; its rules for runtime dependencies and for LGPL/GPL stand.
- The CI license check ([ADR-0017](0017-ci-pipeline.md)) accepts the reviewed entries and rejects every other license that is not on its allowlist.
- The check reads the installed environment, which contains the development group, and walks the requirements of Bombarda: it fails when a reviewed package is in the runtime dependency tree. The reviewer still checks that a reviewed package is not imported by the code under `src/`. If a reviewed package ever becomes a runtime dependency, its entry must be removed in the same change.
- Moving a package from the development group to the runtime dependencies is a license decision, not only a packaging change.
- [ADR-0031](0031-runtime-dependency-licenses.md) amends this one: it allows MIT-CMU and accepts MPL-2.0 for runtime packages reviewed one by one; the development-only rule stays for `REVIEWED`.
