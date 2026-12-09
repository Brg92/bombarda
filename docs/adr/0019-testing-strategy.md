# ADR-0019 — Testing strategy and coverage thresholds

- **Status:** Accepted
- **Date:** 2026-12-08
- **Originating open decision:** D-18

## Context
Bombarda's value depends on correctly parsing noisy device output (logcat, tombstones, ANR traces, UI trees) and on generating malformed input. The work plan defines only a domain coverage threshold. The test approach must catch regressions during development, not only in CI, and its exclusions must not become a way to skip testing adapters.

## Options considered
1. **Layered strategy with explicit thresholds and a narrow device boundary** — test types chosen per layer, coverage on domain, overall and new code, with a single excluded transport package.
2. **Coverage threshold only** — simple, but says nothing about which tests to write and invites broad exclusions.

## Decision
Tests are organized by layer as follows, with coverage enforced on the domain, on the whole code base and on each PR's new code; only the device transport package is excluded from coverage.

| Layer | Test type | Purpose |
|---|---|---|
| Domain | unit + property-based (Hypothesis) | rules and value objects under thousands of generated inputs |
| Application | async unit tests with fake ports | state machine, event bus, strategies, crash recovery |
| Adapters | contract test suite per port | Android adapters and fakes honor the same contract (ADR-0003) |
| Adapters | golden tests on recorded samples | logcat, tombstone and ANR parsing, retrace, UI tree pruning |
| Reporting | snapshot tests | generated HTML and Markdown do not change unintentionally |
| System | end-to-end on the test target app | every catalogued crash is found (ADR-0007, ADR-0017) |
| Architecture | import-linter | Dependency Rule between layers |

**Coverage thresholds** (configured in `pyproject.toml`, enforced in CI):
- `domain` ≥ 90%;
- overall ≥ 80%;
- new code in each PR ≥ 80% (`pytest-cov` + `diff-cover` against `main`).

**Device boundary.** Every impure call to `adbutils`, `uiautomator2` or `subprocess` lives in a dedicated transport sub-package, `infrastructure/platforms/android/transport/`. It contains thin wrappers only, no parsing or decision logic, and it is the only Python package excluded from coverage (besides `fixtures/`, which is not Python product code). Parsers and logic — logcat, tombstone and ANR parsing, `tree_pruner`, `state_hasher`, retrace, static mapping — sit outside it and are subject to the thresholds through golden and contract tests.

**Golden samples from spikes.** Spikes S-01, S-03 and S-07 save the raw device output they observe (logcat streams, tombstones and exit-info dumps, UI hierarchy dumps from Views, Compose, Flutter and WebView apps) together with the Android version and device type. These files become the initial golden test corpus of the Android adapters.

**Local tooling and rules.**
- pre-commit hooks run ruff, ruff-format and pyright on staged files and lint-imports on the whole import graph, and a `commit-msg` hook rejects tool-generated attribution (co-author trailers, generated-by footers) in commit messages.
- Every bug fix adds a regression test that fails without the fix.

## Consequences
- **Deviation from the specification:** §7 gains the `transport/` sub-package under `infrastructure/platforms/android/`; `driver.py`, `ui_adapter.py`, `sentinel.py` and `static_mapper.py` keep their logic but delegate raw device calls to it.
- An import-linter contract enforces that `transport/` imports nothing from the application layer or from parsers; keeping `transport/` free of logic, and modules free of mutable global state, is enforced in code review.
- Mutation testing is out of scope for v0.1 and is reconsidered after M3.
- Golden samples must be checked for personal data before being committed.
