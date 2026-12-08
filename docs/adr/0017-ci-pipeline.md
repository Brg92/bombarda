# ADR-0017 — CI pipeline: checks and phasing

- **Status:** Accepted
- **Date:** 2026-12-08
- **Originating open decision:** D-16

## Context
The work plan requires "CI active" as an M1 exit criterion without defining it. The repository is public, `main` is protected, PRs are squash-merged by the maintainer, and GitHub secret scanning with push protection is enabled. During M0 the repository contains documents only.

## Options considered
1. **Document checks during M0** (PR title, tool-generated attribution such as co-author trailers and generated-by footers, specification immutability) — protects rules early, but adds a workflow while there is no code and one maintainer reviews everything.
2. **Full pipeline from M1** — every check arrives together with the code it protects.
3. **Emulator end-to-end tests on every PR** — maximum safety, but 10–20 minute PRs and emulator flakiness.

## Decision
No CI runs during M0; the pipeline below starts with M1 on GitHub Actions, and emulator end-to-end tests start with M3 as a non-blocking nightly and on-demand job.

**Required on every PR (from M1):**
- governance: PR title is a valid Conventional Commits header; no tool-generated attribution (co-author trailers, generated-by footers) in PR text, commit messages or branch names, and no local-only tool configuration files tracked; `docs/00-specification.md` unchanged;
- `ruff check` and `ruff format --check`;
- `pyright` in strict mode;
- `pytest` with the coverage thresholds of ADR-0019 (domain ≥ 90%, overall ≥ 80%, diff coverage ≥ 80% via `diff-cover` against `main`);
- `import-linter` contracts for the Dependency Rule;
- SPDX license header present in source files; dependency licenses compatible with ADR-0002; `uv lock --check`; `pip-audit`;
- Python matrix 3.11, 3.12, 3.13;
- `fixtures/` excluded from all Python checks (ADR-0007).

**From M3, not blocking:** build of `fixtures/dummy-app/` (only when it changes) and end-to-end runs on an Android emulator, nightly and on PRs labeled `e2e`.

**Always:** Dependabot updates for GitHub Actions and Python dependencies.

## Consequences
- Required status checks are added to the `main` protection once the M1 workflows exist.
- Workflows run with read-only `GITHUB_TOKEN` permissions (repository default) and elevate per job only when needed.
- The fastest checks (ruff, ruff-format, pyright and the commit message attribution check) also run locally through pre-commit hooks (ADR-0019); coverage, governance on PR text, security, license and matrix checks run in CI only.
- Branch naming enforcement can move to a repository ruleset later; it is out of scope for M1.
