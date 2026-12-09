# Contributing to Bombarda

Thanks for your interest in Bombarda. This document describes how work is organized, how to name branches and commits, and how changes are reviewed.

> **Current phase: Milestone 1 (skeleton and minimal domain).** Milestone 0 was closed on 2026-12-09. See [docs/01-work-plan.md](docs/01-work-plan.md).

---

## 1. Language

All repository content is written in **English**: documentation, ADRs, code, comments, docstrings, commit messages, PR titles and descriptions, issues, CLI help and log output.

## 2. Project documents

| Document | Purpose |
|---|---|
| [docs/00-specification.md](docs/00-specification.md) | Master blueprint. Not edited directly: deviations are recorded as ADRs. |
| [docs/01-work-plan.md](docs/01-work-plan.md) | Milestones, sequencing, Definition of Done. |
| [docs/02-backlog.md](docs/02-backlog.md) | Tasks per milestone. Keep statuses current (☐ to do · ◐ in progress · ☑ done). |
| [docs/03-open-decisions.md](docs/03-open-decisions.md) | Choices still to be made. |
| [docs/04-risks.md](docs/04-risks.md) | Risk register. |
| [docs/05-spikes.md](docs/05-spikes.md) | Time-boxed technical experiments. |
| [docs/adr/](docs/adr/) | Architecture Decision Records. |

### Recording a decision
1. Copy [docs/adr/0000-template.md](docs/adr/0000-template.md) to the next number (`0002-short-title.md`).
2. Fill in context, options, decision and consequences.
3. Update the status of the matching `D-XX` entry in `docs/03-open-decisions.md`.

## 3. Branches

- Format: `<type>/<short-description>` — lowercase, words separated by hyphens, no spaces or underscores, ideally under 50 characters.
- Optionally reference the backlog task: `feat/m2-3-cli-flags`.
- Types: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`, `ci`, `build`, `perf`, `style`.
- Examples: `feat/intent-fuzzer`, `fix/logcat-pid-filter`, `docs/adr-0002-config-format`, `chore/ruff-setup`.
- The description must be meaningful; rename the branch (`git branch -m <type>/<description>`) if its type or name no longer matches the work.
- `main` is the default branch. Nobody commits directly to it.

## 4. Commits — Conventional Commits 1.0.0

```text
<type>(<optional scope>): <description>

<optional body: what and why, wrapped at 72 characters>

<optional footer: Refs: M3-6 · Closes #12 · BREAKING CHANGE: ...>
```

- Description in the imperative mood, lowercase first letter, no trailing period, header ≤ 72 characters.
- Scopes: `domain`, `application`, `cli`, `android`, `llm`, `reporting`, `skills`, `docs`, `adr`, …
- Breaking changes: `feat(cli)!: …` and/or a `BREAKING CHANGE:` footer.
- Examples:
  - `docs(adr): add ADR-0002 on configuration format`
  - `feat(android): stream logcat crashes into CrashEvent`
  - `fix(sentinel): keep pid filter across app restarts`
  - `chore: configure ruff and pytest`

### Small, readable commits
- Each commit does **one logical thing**, builds and passes tests on its own, and can be understood by a reviewer in isolation.
- Keep refactors, formatting and behavior changes in separate commits.
- Clean up history (squash fixups, reorder) before requesting review.
- Every bug fix includes a regression test that fails without the fix. See [ADR-0019](docs/adr/0019-testing-strategy.md) for the testing strategy and coverage thresholds.

## 5. Pull Requests

- **Every milestone is delivered through Pull Requests.** No direct pushes to `main`.
- **Large milestones are split into several PRs**, each a coherent, reviewable step — for example M3: `static_mapper` → `sentinel` → `intent_fuzzer` → blind run wiring. A PR should be readable in one sitting; if it grows too large, split it.
- Title follows the commit header format: `feat(cli): add doctor subcommand`.
- The description is a **review report** that follows [.github/pull_request_template.md](.github/pull_request_template.md): summary, context (milestone, backlog tasks, decisions, ADRs, merge order), changes by commit, deviations from the specification, how it was verified, a review guide (where to start, what needs the closest look, open doubts) and follow-ups.
- The report is written when the work is finished and the PR is opened, and updated whenever new commits are pushed.

### Merging
- **Only the maintainer merges Pull Requests.** Authors open the PR and address review comments; they never merge it themselves.
- A PR is merged only when all required checks pass and review comments are resolved.
- Pull Requests are merged into `main` with **Squash and merge**: each PR becomes a single commit on `main`. Its header is the PR title, so the title must be a valid Conventional Commits header; its body lists the PR's commits.
- Keep each PR to one logical change, since it becomes one commit on `main`. Small commits remain the unit of review inside the PR.
- The source branch is deleted automatically after the merge.

## 6. Architecture rules

- Clean Architecture + Hexagonal (Ports & Adapters) with a strict **Dependency Rule**: the `domain` package imports no external library and performs no I/O.
- No global singletons: state lives in an injected `SessionContext`; all wiring happens in the Composition Root (`cli.py`).
- No busy-waiting or arbitrary `sleep` loops: event- and stream-driven via `asyncio`.
- No stringly-typed data: coordinates, payloads, intents and stacktraces are validated value objects.
- Work in vertical slices ([ADR-0001](docs/adr/0001-clean-architecture-vertical-slices.md)).
- Tooling: `uv`, `ruff`, `pytest`, type annotations everywhere.

## 7. Local development setup

Requirements: Linux, [uv](https://docs.astral.sh/uv/) and Git. uv installs a suitable Python (3.11 or later) if none is available.

```bash
# Create the virtual environment with the locked development dependencies
uv sync

# Install the pre-commit and commit-msg hooks
uv run pre-commit install --hook-type pre-commit --hook-type commit-msg
```

The hooks run ruff, ruff-format and pyright on staged files and reject co-author trailers and generated-by footers in commit messages ([ADR-0019](docs/adr/0019-testing-strategy.md)).

| Check | Command |
|---|---|
| Lint | `uv run ruff check` |
| Format | `uv run ruff format` (`--check` to verify only) |
| Type check (strict) | `uv run pyright` |
| Tests with overall coverage (≥ 80%) | `uv run pytest` |
| Domain coverage (≥ 90%), after `uv run pytest` | `uv run coverage report --include='src/bombarda/domain/*' --fail-under=90` |
| Lockfile up to date | `uv lock --check` |
| All hooks on every file | `uv run pre-commit run --all-files` |

- `uv run pytest` measures coverage on every run and fails under the overall threshold; add `--no-cov` when running a subset of the tests.
- `fixtures/` is excluded from every Python check ([ADR-0017](docs/adr/0017-ci-pipeline.md)).
- Every source file starts with the header `# SPDX-License-Identifier: Apache-2.0`.

## 8. Safety and ethics

- Bombarda is dual-use: only test apps you own or are explicitly authorized to test. See the disclaimer in the [README](README.md).
- Never commit real credentials, API keys or personal data. Test credentials live in local configuration only.
