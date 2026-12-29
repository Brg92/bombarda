# Contributing to Bombarda

Thanks for your interest in Bombarda. This document describes how work is organized, how to name branches and commits, and how changes are reviewed.

> **Current phase: Milestone 3 (blind end-to-end).** Milestone 0 was closed on 2026-12-09, Milestone 1 on 2026-12-10 and Milestone 2 on 2026-12-12. See [docs/01-work-plan.md](docs/01-work-plan.md).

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
| [docs/08-manual-tests.md](docs/08-manual-tests.md) | Manual tests on a real device and an emulator, recorded at each milestone exit. |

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
- No global singletons: state lives in an injected `SessionContext`; all wiring happens in the Composition Root (`bombarda.cli.compose`, [ADR-0045](docs/adr/0045-command-line-package.md)).
- No busy-waiting or arbitrary `sleep` loops: event- and stream-driven via `asyncio`.
- No stringly-typed data: coordinates, payloads, intents and stacktraces are validated value objects.
- Work in vertical slices ([ADR-0001](docs/adr/0001-clean-architecture-vertical-slices.md)).
- Tooling: `uv`, `ruff`, `pytest`, type annotations everywhere.

### Architecture contracts

[import-linter](https://import-linter.readthedocs.io/) reads the imports of the `bombarda` package and fails when they break one of the contracts declared under `[tool.importlinter]` in `pyproject.toml`:

| Contract (`id`) | Enforces |
|---|---|
| `layers` | The Dependency Rule: `cli` may import every layer, `config` and `infrastructure` may import `application` and `domain` but not each other, `application` may import `domain`, `domain` imports none of them. So no layer imports `cli`, and only `cli` imports `config` ([ADR-0036](docs/adr/0036-composition-root-and-platform-factory.md)). Indirect imports count. |
| `pure-domain` | `domain` imports only the standard library and itself ([ADR-0005](docs/adr/0005-pure-domain-pydantic-in-adapters.md)): no third-party package and nothing else from `bombarda`. |
| `thin-transport` | `infrastructure/platforms/android/transport/` imports nothing from `bombarda` but `domain` and itself, so neither the application layer nor parsers and logic ([ADR-0019](docs/adr/0019-testing-strategy.md)). Third-party packages are allowed. |
| `adbutils-in-transport` | Only `infrastructure/platforms/android/transport/` imports `adbutils` ([ADR-0019](docs/adr/0019-testing-strategy.md)). Direct imports only: modules that use transport reach it indirectly. |
| `subprocess-in-transport` | Only `infrastructure/platforms/android/transport/` imports `subprocess` ([ADR-0035](docs/adr/0035-emulator-autostart.md)). Direct imports only. |

```bash
uv run lint-imports                           # every contract
uv run lint-imports --contract pure-domain    # one contract, by id
```

- `pure-domain` and `thin-transport` use the `allow_only` contract type of [scripts/import_contracts.py](scripts/import_contracts.py). It states what is allowed, so a new dependency or a new module never requires a change to it. The standard library is `sys.stdlib_module_names` of the interpreter that runs the check.
- Imports under `if TYPE_CHECKING:` or inside a function count. Imports made at run time through `importlib` or `__import__` are not seen: that remains a matter for review.
- Every directory with modules needs an `__init__.py`: import-linter skips the others, and `tests/test_package.py` fails on them.
- Fix a broken contract by moving the code or by depending on a port. Changing a contract changes the architecture and needs an ADR.

## 7. Local development setup

Requirements: Linux, [uv](https://docs.astral.sh/uv/) 0.12 (pinned by `required-version` in `pyproject.toml`, which CI also reads) and Git. uv installs a suitable Python (3.11 or later) if none is available.

```bash
# Create the virtual environment with the locked development dependencies
uv sync

# Install the pre-commit and commit-msg hooks
uv run pre-commit install --hook-type pre-commit --hook-type commit-msg
```

The hooks run ruff, ruff-format and pyright on staged files, check the [architecture contracts](#architecture-contracts), and reject co-author trailers and generated-by footers in commit messages ([ADR-0019](docs/adr/0019-testing-strategy.md)).

| Check | Command |
|---|---|
| Lint | `uv run ruff check` |
| Format | `uv run ruff format` (`--check` to verify only) |
| Type check (strict) | `uv run pyright` |
| Architecture contracts | `uv run lint-imports` |
| Tests with overall coverage (≥ 80%) | `uv run pytest` |
| Domain coverage (≥ 90%), after `uv run pytest` | `uv run coverage report --include='src/bombarda/domain/*' --fail-under=90` |
| Lockfile up to date | `uv lock --check` |
| All hooks on every file | `uv run pre-commit run --all-files` |

- `uv run pytest` measures coverage on every run and fails under the overall threshold; add `--no-cov` when running a subset of the tests.
- `fixtures/` is excluded from every Python check ([ADR-0017](docs/adr/0017-ci-pipeline.md)).
- Every source file starts with the header `# SPDX-License-Identifier: Apache-2.0`.

### Tests on a real device

The `DeviceDriver` contract also runs against a connected device or emulator. The required checks have none, so the module is skipped unless `BOMBARDA_TEST_DEVICE` holds a serial listed by `adb devices`:

```bash
BOMBARDA_TEST_DEVICE=<serial> uv run pytest tests/contracts/test_android_device_driver.py --no-cov -rxX
```

It reads from the device, and it installs, starts, stops and uninstalls one app of its own, `dev.bombarda.testapp` ([fixtures/install-app](fixtures/install-app/README.md)); nothing else on the device is changed. It needs `adb` on `PATH` and `aapt2` from the SDK build-tools (`ANDROID_HOME`). Some phones ask on their screen to confirm each install over USB. A test that needs an operation of a later backlog task is expected to fail, and names that task.

#### The install test app

The built APKs are committed under `fixtures/install-app/dist/`. After a change to the sources, rebuild them and commit them with their checksums ([ADR-0040](docs/adr/0040-apk-install-launch-rules.md)):

```bash
uv run python scripts/build_install_app.py --bundletool <path to bundletool-all-1.18.3.jar>
```

It needs `ANDROID_HOME` with build-tools 36.1.0 and the platform `android-36`, and a JDK 17 or later. It never runs in CI.

#### The dummy app

The crash target of the end-to-end tests, `dev.bombarda.dummy`, is committed as `fixtures/dummy-app/dist/dummy.apk` ([ADR-0046](docs/adr/0046-dummy-app-build-and-triggers.md)); its crash catalog and the adb command of each entry are in [fixtures/dummy-app](fixtures/dummy-app/README.md). After a change to its sources, rebuild it and commit the APK with its checksum:

```bash
uv run python scripts/build_dummy_app.py
```

It needs `ANDROID_HOME` with build-tools 36.1.0, the platform `android-35` and the NDK `30.0.16248370`, and a JDK 17 or later. It never runs in CI.

The `CrashSentinel` contract runs on a device or emulator with the same variable ([ADR-0050](docs/adr/0050-crash-sentinel-rules.md)). It installs the dummy app if the device does not have it, crashes it through the deep link DL-01, and uninstalls it only if it installed it; it never restarts the adb server. It takes about two minutes, and the kill, clear-data and revoke-permission cases are expected failures until their commands exist:

```bash
BOMBARDA_TEST_DEVICE=<serial> uv run pytest tests/contracts/test_android_crash_sentinel.py --no-cov -rxX
```

The install of an `.apks` has a module of its own, outside the contract, since only Android has the format ([ADR-0059](docs/adr/0059-apks-device-test.md)). It installs the archive of the test app, checks that the device holds the splits chosen for it and that the app starts, and uninstalls it:

```bash
BOMBARDA_TEST_DEVICE=<serial> uv run pytest tests/contracts/test_android_apks_install.py --no-cov -rsP
```

It needs `adb` on `PATH` and `aapt2` (`ANDROID_HOME` or `PATH`), and fails without it; it needs neither bundletool nor Java. `-rsP` shows the device spec it read and the files it found installed. The archive, `fixtures/install-app/dist/app.apks`, is committed: after a change to the sources of the test app, rebuild it with the other artifacts, with `uv run python scripts/build_install_app.py --bundletool <path to bundletool-all-1.18.3.jar>` (tools in [fixtures/install-app](fixtures/install-app/README.md)), which also writes its checksum to `fixtures/install-app/SHA256SUMS`.

The end-to-end tests of the blind session are in `tests/e2e/` ([ADR-0061](docs/adr/0061-blind-end-to-end-test.md)) and use the same variable. They install the dummy app, clear its data before each run and uninstall it; nothing else on the device is changed, apart from a screen dump that is written and removed.

```bash
BOMBARDA_TEST_DEVICE=<serial> uv run pytest tests/e2e/test_dummy_blind_run.py --no-cov -rP
```

```bash
BOMBARDA_TEST_DEVICE=<serial> uv run pytest tests/e2e/test_dummy_buttons.py --no-cov -rP
```

The first runs `bombarda run --blind` as a child process and checks the summary against the crash catalog, stops a run with Ctrl+C, and compares what two sessions of one seed send; it takes several times its `--duration`. The second taps the buttons of ANR-01, NAT-01 and FLOOD-01, which no intent reaches, while the crash sentinel watches. `-rP` shows the summary and the detection times. The helpers of both are tested in CI, without a device.

The `HostDiagnostics` contract runs on the real host with the same variable, and only reads the host and its devices:

```bash
BOMBARDA_TEST_DEVICE=<serial> uv run pytest tests/contracts/test_android_host_diagnostics.py --no-cov
```

The `StaticAnalyzer` contract reads recorded `aapt2` output in CI. With `BOMBARDA_TEST_AAPT2=1` it runs once more with the `aapt2` of this host (`ANDROID_HOME` or `PATH`); it needs no device ([ADR-0047](docs/adr/0047-static-mapper-reading-an-apk.md)):

```bash
BOMBARDA_TEST_AAPT2=1 uv run pytest tests/contracts/test_android_static_analyzer.py --no-cov
```

### Tests that start an emulator

The `EmulatorLauncher` contract also runs against a real AVD ([ADR-0035](docs/adr/0035-emulator-autostart.md)). The module is skipped unless `BOMBARDA_TEST_AVD` holds a name listed by `emulator -list-avds`:

```bash
BOMBARDA_TEST_AVD=<name> uv run pytest tests/contracts/test_android_emulator_launcher.py --no-cov
```

It needs the Android Emulator, an `adb` on `PATH` and a usable `/dev/kvm`. It boots the AVD four times, headless and with `-read-only`, which leaves the disk images of the AVD unchanged, and stops each instance it started. Devices and emulators already connected are not touched.

## 8. Continuous integration

Two GitHub Actions workflows run on every pull request ([ADR-0017](docs/adr/0017-ci-pipeline.md)), and a third, not required, [runs the device tests on an emulator](#device-tests-on-an-emulator-e2eyml). Their results are summarized by two final jobs, and **those two are the required status checks of `main`**:

| Required check | Workflow | Passes when |
|---|---|---|
| `ci-ok` | [ci.yml](.github/workflows/ci.yml) | every quality job succeeded (none failed or was cancelled) |
| `governance-ok` | [governance.yml](.github/workflows/governance.yml) | every governance job succeeded |

The other jobs are not marked as required one by one: adding or renaming a job never touches the branch protection. `ci.yml` also runs on every push to `main`; `governance.yml` runs on pull requests only.

### Quality checks (`ci.yml`)

Run the same commands locally before pushing. Everything runs from the repository root after `uv sync`.

| Job | What it checks | Run it locally |
|---|---|---|
| `lint` | ruff lint and format | `uv run ruff check` and `uv run ruff format --check` |
| `pyright` | strict type check | `uv run pyright` |
| `import-linter` | [architecture contracts](#architecture-contracts) | `uv run lint-imports` |
| `pytest (3.11)`, `(3.12)`, `(3.13)` | tests, overall coverage ≥ 80%, domain coverage ≥ 90% | `uv run pytest`, then `uv run coverage report --include='src/bombarda/domain/*' --fail-under=90`. Another interpreter: `uv run --python 3.11 pytest` (this rebuilds `.venv`; run `uv sync` afterwards to restore it) |
| `diff-cover` | new code ≥ 80% covered, against the base branch (pull requests only) | `uv run pytest --cov-report=xml:/tmp/coverage.xml`, then `uv run diff-cover /tmp/coverage.xml --compare-branch=origin/main --fail-under=80` |
| `uv lock --check` | `uv.lock` matches `pyproject.toml` | `uv lock --check` |
| `pip-audit` | no known vulnerability in the locked dependencies | `uv export --locked --no-emit-project --format requirements-txt --output-file /tmp/requirements.txt`, then `uvx pip-audit==2.10.1 --requirement /tmp/requirements.txt --no-deps --disable-pip` (keep the version in step with `PIP_AUDIT_VERSION` in `ci.yml`) |
| `SPDX headers` | every `.py` file under `src/`, `tests/` and `scripts/` has the header | `uv run python scripts/check_spdx_headers.py src tests scripts` |
| `dependency licenses` | installed dependencies use a license allowed by [ADR-0002](docs/adr/0002-apache-2-0-license.md) | `uv run python scripts/check_licenses.py` |

- A dependency whose license is not on the allowlist fails `dependency licenses`. Replace it, or review it: a weak copyleft license on a development-only dependency can be added to `REVIEWED` in `scripts/check_licenses.py` as [ADR-0027](docs/adr/0027-development-only-dependency-licenses.md) describes, and one on a runtime dependency to `RUNTIME_REVIEWED` under the conditions of [ADR-0031](docs/adr/0031-runtime-dependency-licenses.md); any other case follows [ADR-0002](docs/adr/0002-apache-2-0-license.md). A package listed in `REVIEWED` that is in the runtime dependency tree fails the check.
- The workflow files themselves can be linted with `uvx --from actionlint-py actionlint`.

### Device tests on an emulator (`e2e.yml`)

[e2e.yml](.github/workflows/e2e.yml) runs `tests/e2e/` and the `DeviceDriver`, `.apks` install and `CrashSentinel` contracts on an Android emulator ([ADR-0063](docs/adr/0063-nightly-emulator-job.md)). It is not a required check.

It runs every night at 02:17 UTC on `main`, on a pull request once the maintainer adds the label `e2e` (and again on every later push while the label stays), and by hand, with API level 36 or 29:

```bash
gh workflow run e2e.yml -f api-level=29
```

To read a run, open it under *Actions → E2E* or with `gh run view <run id> --log`. Its artifact `tests-api<level>-attempt<n>` holds the output of pytest, with the summaries the tests print, the delays from each intent to its crash and the time of each test. A failed run also has `logcat-api<level>-attempt<n>`, the log of the device. Both are kept for 5 days. An emulator that does not boot is started once more; a test is never retried. A test that fails there and not on a local emulator is reported, not loosened.

GitHub disables the schedule of a public repository after 60 days without activity; enable it again with `gh workflow enable e2e.yml`.

### Governance checks (`governance.yml`)

| Job | What it checks | Run it locally |
|---|---|---|
| `PR title` | Conventional Commits header (CONTRIBUTING §4), at most 72 characters; Dependabot is exempt from the length limit only | `PR_TITLE='ci: add a thing' PR_AUTHOR=Brg92 uv run python scripts/check_pr_title.py` |
| `no tool-generated attribution` | no co-author trailer or "generated with/by" footer in the PR title, the PR body, any commit message of the PR, or the branch name | `uv run python scripts/check_commit_msg.py --verbatim <file>` for a message, `BRANCH_NAME=$(git branch --show-current) uv run python scripts/check_branch_name.py` for the branch |
| `no tracked local-only files` | none of the paths listed in `LOCAL_ONLY_PATHS` is tracked by git | `LOCAL_ONLY_PATHS=$'first/path\nsecond/path' uv run python scripts/check_local_only_files.py` |
| `specification unchanged` | `docs/00-specification.md` is identical to the base branch | `git diff --exit-code origin/main...HEAD -- docs/00-specification.md` |

The commit message check also runs locally as the `commit-msg` hook ([section 7](#7-local-development-setup)).

The `PR title` job skips the 72-character limit, and only that rule, when the pull request author is exactly `dependabot[bot]`: when Dependabot edits a requirement in `pyproject.toml` it writes titles such as `update <package> requirement from <range> to <range> in the python group`, which no configuration can shorten. The title is still checked for type, scope, lowercase description and trailing period. The squash commit on `main` then carries the long header.

#### The `LOCAL_ONLY_PATHS` variable

The list of local-only files (personal tool configuration that must stay on a developer's machine) is deliberately not written in the repository. The maintainer keeps it in the repository variable `LOCAL_ONLY_PATHS` (*Settings → Secrets and variables → Actions → Variables*):

- one pattern per line; blank lines and lines starting with `#` are ignored;
- a pattern without a slash matches a file or directory of that name at any depth;
- a pattern with a slash is matched from the repository root; a match on a directory covers everything below it;
- `*`, `?` and `[...]` are wildcards, and `*` also matches `/`.

While the variable is empty or missing the check is skipped and the job prints a warning. Contributors keep such files out of git through `.git/info/exclude`, never through `.gitignore`.

## 9. Safety and ethics

- Bombarda is dual-use: only test apps you own or are explicitly authorized to test. See the disclaimer in the [README](README.md).
- Never commit real credentials, API keys or personal data. Test credentials live in local configuration only.
