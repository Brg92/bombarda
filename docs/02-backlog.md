# Backlog v0.1

> Organized by milestone (see [work plan](01-work-plan.md)). Estimates are indicative person-days, to be revised after M0.
> ID format: `M<milestone>-<n>`. Status: ☐ to do · ◐ in progress · ☑ done.

## M0 — Decision foundations
- ☑ **M0-1** Close the blocking decisions (D-01, D-02, D-03, D-05, D-07, D-11, D-12, D-16, D-18) → ADRs
- ☐ **M0-2** Run architecture spikes S-01, S-03, S-06, S-07 and S-09 and record the outcomes; save raw device samples from S-01, S-03 and S-07 as golden test data ([ADR-0019](adr/0019-testing-strategy.md))
- ☑ **M0-3** Design the "Dummy" target app: catalog of expected crashes (ID, trigger, expected exception)
- ☐ **M0-4** Define the domain model on paper: entities, value objects, events, ports (diagram + pseudocode signatures)
- ☐ **M0-5** Define the state machine: states, transitions, triggering events, error behavior
- ☐ **M0-6** Final text of the legal/ethical disclaimer
- ◐ **M0-7** Update plan and backlog with M0 outcomes

## M1 — Skeleton & minimal Domain
- ☐ **M1-1** Initialize repo: `pyproject.toml` (uv), ruff, pyright strict, pytest + Hypothesis, coverage thresholds, pre-commit hooks ([ADR-0019](adr/0019-testing-strategy.md)) (0.5)
- ☐ **M1-2** CI on GitHub Actions with the checks of [ADR-0017](adr/0017-ci-pipeline.md); add them as required status checks on `main` (1)
- ☐ **M1-3** Domain: value objects (`Coordinates`, `PackageName`, `IntentSpec`, `StackTrace`, `Secret`…) (1)
- ☐ **M1-4** Domain: entities `UINode`, `AppMetadata`, `CrashEvent`, `ActionCommand` + subtypes (1)
- ☐ **M1-5** Domain: events and `SessionContext` (0.5)
- ☐ **M1-6** Domain: minimal ports `DeviceDriver`, `CrashSentinel`, `StaticAnalyzer` (0.5)
- ☐ **M1-7** Application: asynchronous event bus + tests (1)
- ☐ **M1-8** Architecture contracts with import-linter: `domain` imports nothing outside the standard library; `transport/` imports nothing from the application layer or parsers (0.5)

## M2 — Device reconnaissance
- ☐ **M2-1** `AndroidDriver`: device enumeration, physical vs emulator, SDK, root (1)
- ☐ **M2-2** Third-party app list and basic metadata (0.5)
- ☐ **M2-3** Typer CLI: `run` / `doctor` / `list` command structure, all flags with validation (1)
- ☐ **M2-4** `doctor`: binary checks (`adb`, `aapt2`, `retrace`, Java per spike S-10), udev, configured LLM model and endpoint ([ADR-0018](adr/0018-no-default-llm.md)) (1)
- ☐ **M2-5** Interactive target selection (0.5)
- ☐ **M2-6** Install from `--apk`, device splits and `.apks` ([ADR-0009](adr/0009-package-formats.md)), app start and stop (1)
- ☐ **M2-7** Automatic headless emulator start if no device (1)
- ☐ **M2-8** Composition Root: dependency assembly based on flags (0.5)
- ☐ **M2-9** Spike S-02: split APK extraction and reinstall (0.5)
- ☐ **M2-10** Spike S-10: R8 retrace and Java prerequisites, before `doctor` (M2-4) (0.5)

## M3 — Blind end-to-end
- ☐ **M3-1** `static_mapper`: exported components, intent filters, deep links (1.5)
- ☐ **M3-2** `static_mapper`: stack detection (Flutter/RN/Compose/WebView) (0.5)
- ☐ **M3-3** Package extraction from device in `-p` mode (0.5)
- ☐ **M3-4** `sentinel`: logcat stream → `CrashEvent` (Java, native, ANR, plus non-fatal logged exceptions and StrictMode violations as LOW per [ADR-0015](adr/0015-crash-severity-levels.md)) (2.5)
- ☐ **M3-5** Stacktrace deduplication (normalized signature) (1)
- ☐ **M3-6** `intent_fuzzer` with seeded generator (`--seed`) (2)
- ☐ **M3-7** Command ring buffer (0.5)
- ☐ **M3-8** Reduced FSM + `--blind` navigation mode with intensity profiles ([ADR-0004](adr/0004-intensity-and-navigation-axes.md)) + recovery (app restart after crash) (1.5)
- ☐ **M3-9** Rich summary at end of run (+ seed printout) (0.5)
- ☐ **M3-10** End-to-end test on the Dummy app (1)

## M4 — Deterministic UI chaos
- ☐ **M4-1** uiautomator2 `ui_adapter` → `UINode` (1)
- ☐ **M4-2** Per-stack `tree_pruner` (2)
- ☐ **M4-3** Structural `state_hasher` (1)
- ☐ **M4-4** `NavigationGraph` + hash-guided random exploration (1.5)
- ☐ **M4-5** `concurrency_hammer` (1)
- ☐ **M4-6** `lifecycle_thrasher`: rotation, permissions, network, background (2)
- ☐ **M4-7** Device state restore in `TEARDOWN` (also on exception/Ctrl-C) (1)
- ☐ **M4-8** Spike S-05: cut the network without losing adb (0.5)

## M5 — AI navigation
- ☐ **M5-1** `NavigatorPort` + exchange format (JSON tree → typed command) (1)
- ☐ **M5-2** LiteLLM adapter with structured output, retries, timeouts (1.5)
- ☐ **M5-3** `skill_loader` + selection by screen type (1)
- ☐ **M5-4** Writing the 4 skills (1.5)
- ☐ **M5-5** `INFILTRATING` / `EXPLORING` states, LLM navigation mode with intensity profiles ([ADR-0004](adr/0004-intensity-and-navigation-axes.md)) (1.5)
- ☐ **M5-6** Test credentials with placeholders (never sent to the LLM) (0.5)
- ☐ **M5-7** Token budget, cost estimate, personal data redaction with `--no-redact` and first-run warning ([ADR-0013](adr/0013-redaction-for-cloud-llms.md)) (1)
- ☐ **M5-8** Spike S-08: post-login emulator snapshots (0.5)

## M6 — Forensics & Report
- ☐ **M6-1** Chain of Responsibility pipeline (1)
- ☐ **M6-2** R8 retrace handler (`--mapping`) (1)
- ☐ **M6-3** Source mapping handler (`--source`) (1)
- ☐ **M6-4** Severity classifier (0.5)
- ☐ **M6-5** Forensic screenshots and logs at crash time (1)
- ☐ **M6-6** `file_reporter` + HTML/MD templates (`--save`, `--out`) (1.5)
- ☐ **M6-7** `--ci`: non-interactive mode and exit code (0.5)

## M7 — Hardening & Release
- ☐ **M7-1** App pinning / foreground watchdog (`--no-pin`) (1)
- ☐ **M7-2** Battery temperature monitor with automatic pause (0.5)
- ☐ **M7-3** System package blocklist for fuzzing (0.5)
- ☐ **M7-4** `--polite` (according to S-06 outcome) (2)
- ☐ **M7-5** `--wipe` (0.5)
- ☐ **M7-6** Complete README, CONTRIBUTING, examples (1)
- ☐ **M7-7** `pipx` / `uv tool` packaging, `v0.1.0` release (0.5)
- ☐ **M7-8** Spike S-04: app pinning without user interaction (0.5)

## Later (v0.2 candidates)
> Not scheduled. Recorded by the M0 decisions so they are not lost.
- ☐ **V2-1** `bombarda replay <report>`: re-execute the recorded commands of a report ([ADR-0011](adr/0011-replay-and-rerun.md))
- ☐ **V2-2** Parallel multi-device sessions ([ADR-0012](adr/0012-single-device-per-session.md))
- ☐ **V2-3** `--fail-on <level>` severity threshold for `--ci` ([ADR-0015](adr/0015-crash-severity-levels.md))
- ☐ **V2-4** System keyring as a credential source ([ADR-0014](adr/0014-test-credential-handling.md))
