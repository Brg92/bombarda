# Backlog v0.1

> Organized by milestone (see [work plan](01-work-plan.md)). Estimates are indicative person-days, a reference and not a commitment: the actual time of M0 and M1 is recorded when each closes, and the estimates are recalibrated from it before M2.
> ID format: `M<milestone>-<n>`. Status: ☐ to do · ◐ in progress · ☑ done.

## M0 — Decision foundations
- ☑ **M0-1** Close the blocking decisions (D-01, D-02, D-03, D-05, D-07, D-11, D-12, D-16, D-18) → ADRs
- ☑ **M0-2** Run architecture spikes S-01, S-03, S-06, S-07 and S-09 and record the outcomes; save raw device samples from S-01, S-03 and S-07 as golden test data ([ADR-0019](adr/0019-testing-strategy.md)) — samples are saved outside the repository and committed after review in M1-9
- ☑ **M0-3** Design the "Dummy" target app: catalog of expected crashes (ID, trigger, expected exception)
- ☑ **M0-4** Define the domain model on paper: entities, value objects, events, ports (diagram + pseudocode signatures)
- ☑ **M0-5** Define the state machine: states, transitions, triggering events, error behavior
- ☑ **M0-6** Final text of the legal/ethical disclaimer
- ☑ **M0-7** Update plan and backlog with M0 outcomes

## M1 — Skeleton & minimal Domain
- ☑ **M1-1** Initialize repo: `pyproject.toml` (uv), ruff, pyright strict, pytest + Hypothesis, coverage thresholds, pre-commit hooks ([ADR-0019](adr/0019-testing-strategy.md)) (0.5)
- ☑ **M1-2** CI on GitHub Actions with the checks of [ADR-0017](adr/0017-ci-pipeline.md); add them as required status checks on `main` (1)
- ☑ **M1-3** Domain: value objects (`Coordinates`, `PackageName`, `IntentSpec`, `StackTrace`, `Secret`…) (1)
- ☑ **M1-4** Domain: entities `UINode`, `AppMetadata`, `CrashEvent`, `ActionCommand` + subtypes (1)
- ☑ **M1-5** Domain: events and `SessionContext` (0.5)
- ☑ **M1-6** Domain: minimal ports `DeviceDriver`, `CrashSentinel`, `StaticAnalyzer` (0.5)
- ☑ **M1-7** Application: asynchronous event bus + tests (1)
- ☑ **M1-8** Architecture contracts with import-linter: `domain` imports nothing outside the standard library; `transport/` imports nothing from the application layer or parsers (0.5)
- ☑ **M1-9** Review by hand and commit the golden samples of S-01, S-03 and S-07 from `~/bombarda-spikes/*/samples/` (no personal data, [05-spikes.md](05-spikes.md)); keep S-09's scripts and logs out of the repository (0.5)

## M2 — Device reconnaissance
- ☑ **M2-1** `AndroidDriver`: device enumeration, physical vs emulator, SDK, root; never run the `adb` binary bundled with `adbutils` ([ADR-0031](adr/0031-runtime-dependency-licenses.md)) (1)
- ☑ **M2-2** Third-party app list and basic metadata ([ADR-0037](adr/0037-third-party-app-listing.md)) (0.5)
- ☑ **M2-3** Typer CLI: `run` / `doctor` / `list` command structure, all flags with validation (1)
- ☑ **M2-4** `doctor`: binary checks (`adb`, `aapt2`, `retrace`, Java 17 or later and where to find `retrace` per spike S-10), udev, configured LLM model and endpoint ([ADR-0018](adr/0018-no-default-llm.md)); the emulator binary, `/dev/kvm` and emulators left running by an earlier session ([ADR-0035](adr/0035-emulator-autostart.md)) (1)
- ☑ **M2-5** Interactive target selection; the device pick goes in front of the error that several ready devices and no `--device` give today ([ADR-0038](adr/0038-list-emulator-start-and-signals.md), [ADR-0043](adr/0043-interactive-target-selection.md)) (0.5)
- ☑ **M2-6** Install from `--apk`, device splits and `.apks` ([ADR-0009](adr/0009-package-formats.md)), app start and stop; select `.apks` splits from `toc.pb` (asset packs and targeting `alternatives` included) and test the selection against bundletool-built fixtures; reject unknown targeting, conditional modules, targeted asset packs and archives without `toc.pb`; in `-p` mode reinstall every file of `pm path` under its own name; check completeness before installing and never trust `Success`; Android 17 refuses the incomplete sets tried, as Android 16 does ([S-02](05-spikes.md#s-02--split-apks) left it open); single APKs, pulled sets, start and stop: [ADR-0040](adr/0040-apk-install-launch-rules.md); `.apks`: [ADR-0041](adr/0041-apks-split-selection.md) (1)
- ☑ **M2-7** Automatic headless emulator start if no device ([ADR-0035](adr/0035-emulator-autostart.md)) (1)
- ☑ **M2-8** Composition Root: dependency assembly based on flags; add the CLI (composition root) as the top layer of the import-linter `layers` contract in `pyproject.toml` (0.5)
- ☑ **M2-9** Spike S-02: split APK extraction and reinstall (0.5)
- ☑ **M2-10** Spike S-10: R8 retrace and Java prerequisites, before `doctor` (M2-4) (0.5)
- ☑ **M2-11** Fail the license check when a package reviewed under [ADR-0027](adr/0027-development-only-dependency-licenses.md) is in the runtime dependency tree; due with the first runtime dependency (0.5)
- ☑ **M2-12** Configuration loading, before `doctor` (M2-4): `config.py` reads the TOML file with `tomllib` and validates it with `pydantic` ([ADR-0006](adr/0006-toml-configuration.md), [ADR-0034](adr/0034-configuration-file-loading.md)); `--config` and the default path `~/.config/bombarda/config.toml`, which may be missing and honors `XDG_CONFIG_HOME` ([ADR-0032](adr/0032-cli-flag-validation.md)); the file as the last source of the model, with the API base tied to it ([ADR-0018](adr/0018-no-default-llm.md)); `config.example.toml`. `pydantic` becomes a direct runtime dependency. Test credentials stay in M5-6 (1)
- ☑ **M2-13** Wire `list` and the emulator start into the composition root, after M2-2, M2-7 and M2-8, before M2-5: a session uses `session_device` and starts an emulator when no device is ready; decide whether `list` does the same; read the `[emulator] avd` configuration key; stop an emulator Bombarda started on SIGINT, SIGTERM and SIGHUP, consistent with the 128 + signal exit codes of [ADR-0024](adr/0024-session-end-rules-and-exit-codes.md) / M6-7 ([ADR-0038](adr/0038-list-emulator-start-and-signals.md)). (1)
- ☑ **M2-14** Harden Milestone 2 before its exit tests, after M2-13: `list` shows devices that are not ready through `HostDiagnostics`; an `ANDROID_ADB_SERVER_PORT` that is not a port is a clear error in every command, where `run` and `list` end with a traceback; the `list_devices` warning names the real state of a device without permissions, not `no`; one `aapt2` lookup for `doctor` and install; the signal scope of [ADR-0038](adr/0038-list-emulator-start-and-signals.md) corrected for `doctor`; the test guard covers `host_diagnostics` ([ADR-0042](adr/0042-milestone-2-hardening.md)) (1)
- ☑ **M2-15** Find an Android device on USB that the user is not allowed to open, which `adb` does not list, and show it in `doctor` and `list` as a device that is not ready, after M2-14 ([ADR-0044](adr/0044-devices-without-usb-access.md)) (0.5)

## M3 — Blind end-to-end
- ☑ **M3-1** `static_mapper`: exported components, intent filters, deep links (1.5)
- ☑ **M3-2** `static_mapper`: stack detection (Flutter/RN/Compose/WebView) (0.5)
- ☑ **M3-3** Package extraction from device in `-p` mode: `fetch_artifact` copies the files since M2-6 ([ADR-0040](adr/0040-apk-install-launch-rules.md)), so what is left is giving that set to the static mapper; native libraries are in the ABI splits, not in the base ([S-02](05-spikes.md#s-02--split-apks)) (0.5)
- ☑ **M3-4** `sentinel`: log stream and `events` records (`am_crash`, `am_anr`) merged into one `CrashEvent` per crash (Java, native, ANR, plus non-fatal logged exceptions and StrictMode violations as LOW per [ADR-0015](adr/0015-crash-severity-levels.md)); no PID filter, restart from the last timestamp, gap report, dropbox and `exit-info` as enrichment only (S-01, S-03); no golden sample holds a crash of another app, so record one or build the fixture by hand; the crash is saved by its publisher (the state machine), never by an event bus subscriber ([ADR-0028](adr/0028-event-bus-semantics.md)) (2.5)
- ☑ **M3-5** Stacktrace deduplication (normalized signature) (1)
- ☑ **M3-6** `intent_fuzzer` with seeded generator (`--seed`) (2)
- ☑ **M3-7** Command ring buffer (0.5)
- ☑ **M3-8a** Session orchestrator for the reduced machine in `application/`, with fakes only: states, transitions and §7.3 scenarios that apply to M3 (no INFILTRATING/EXPLORING, no navigator, no `--wipe`), intensity profiles × `--blind` ([ADR-0004](adr/0004-intensity-and-navigation-axes.md)), recovery and crash loop ([ADR-0020](adr/0020-crash-classification-rules.md), [ADR-0024](adr/0024-session-end-rules-and-exit-codes.md)), the crash saved by its publisher ([ADR-0028](adr/0028-event-bus-semantics.md)), `CrashStreamGap` from `CaptureGap`, `SessionEnded` with its durations ([ADR-0010](adr/0010-session-duration.md)). No device, no CLI. (1.5)
- ☑ **M3-8b** Wire `run --blind` in the composition root: mapper → fuzzer → sentinel → orchestrator, summary from M3-9, exit codes, signals; device check on the emulator with the dummy app. `AndroidDriver._send_intent` runs an adbutils socket call in `asyncio.to_thread`, so a cancellation can wait up to 12 s: make it cancellable or bound it in TEARDOWN (follow-up of M3-4). (1)
- ☑ **M3-9** Summary at end of run (+ seed printout): plain text, as `list` ([ADR-0057](adr/0057-end-of-run-summary.md)) (0.5)
- ☑ **M3-10** End-to-end test on the Dummy app. Verify on a phone what #63 could not: Android 17 (the Pixel needs USB access: doctor reports 'no permissions') and ANR-01, which the Samsung A50 never raised (follow-up of M3-4). Check the detection times again during a full session under load: M3-12 measured the detector alone, on an idle phone. Done in [ADR-0061](adr/0061-blind-end-to-end-test.md): Android 17 not run (no USB permission on the host), ANR-01 not raised by the A50, and the catalog test still fails on Android 10 and on the A50 until M3-21 (1)
- ☑ **M3-11** Build `fixtures/dummy-app/` with the M3 catalog entries (including FLOOD-01) and CTRL-01; first task of M3 (1.5)
- ☑ **M3-12** Check the device-to-host clock conversion and the 5 s settle window on a physical device; evaluate `am start -W` (SM-1, SM-12 of the [state machine](07-state-machine.md)). On the Samsung A50 (Android 11) NAT-01 and FLOOD-01 were detected about 6 s after the trigger, longer than the 5 s settle window: measure and decide the window (follow-up of M3-4). Measured on the A50 (2026-12-27, five tries each): detection 1.3 to 1.6 s after the tap for NAT-01, 1.7 s for FLOOD-01 and 0.9 s after `am start` for INT-01 and DL-01, so the 5 s window stays. The ~6 s seen for #63 came from how it was timed, not from the detector: for NAT-01 and FLOOD-01 the clock started before the app was relaunched (force stop, home key, `am start`, a fixed 3 s pause) and only then tapped. The device clock was 1.82 to 1.85 s ahead (uncertainty 0.03 to 0.06 s). Converted crash times of INT-01 and DL-01 fell 0.35 to 0.43 s after the host sent `am start` and 0.51 to 0.55 s before the event reached the host: that residual includes the real start of the process, so it bounds the conversion error without isolating it; `am start -W` is not adopted as the stable-screen signal (0.5)
- ☑ **M3-13** Write the description of `run` in `src/bombarda/cli.py` so that `bombarda run --help` shows it as one paragraph: today its docstring is wrapped by hand and the help breaks lines in odd places. Look at the descriptions of `doctor`, `list` and every option for the same fault, and add a test that the help of each command holds no line break inside a sentence. Found by the M2 exit tests ([08-manual-tests.md](08-manual-tests.md#milestone-2--device-reconnaissance)) (0.5)
- ☑ **M3-14** Install an `.apks` of the test app in the `DeviceDriver` contract, opt-in with `BOMBARDA_TEST_DEVICE` like the rest of it: install it, check that only the splits chosen for the device are on it and that the app starts, then uninstall it. The archive is a committed fixture with its checksum or is built by the test, which is decided with the task ([ADR-0040](adr/0040-apk-install-launch-rules.md), [fixtures/install-app](../fixtures/install-app/README.md)). It turns check 4b of the M2 exit tests, a one-off script, into a test that runs on the next device ([08-manual-tests.md](08-manual-tests.md#milestone-2--device-reconnaissance)) (1)
- ☐ **M3-15** Nightly end-to-end job on an Android emulator in CI ([ADR-0017](adr/0017-ci-pipeline.md)), with M3-10. Before the job runs `tests/contracts/test_android_device_driver.py`, find and fix why it exits 1 on a device although every case ends as expected (an unclosed socket to the adb server, found by M3-14, cause not investigated: fix the leak if it is in `src/`, do not just silence the warning), and move its adapter imports after the module skip. (1)
- ☑ **M3-16** Split `src/bombarda/cli.py` into a `bombarda.cli` package before the session loop (M3-8b) grows it; no behaviour change (1)
- ☑ **M3-17** Make long subprocesses interruptible: `install`, `aapt2`, `retrace` and the other tool calls end their process when the session is cancelled (SIGINT/SIGTERM), so `asyncio.run` never waits on a worker thread; before M3-8a (1)
- ☑ **M3-18** Terminal and host hardening from the M2 review: `one_line` on every message built from outside data (`_fail`, `summarize`, emulator failure lines), `DeviceId` without non-printable characters, free-space check before unpacking an `.apks`, a bound on `LineReader` lines, `/proc/net/tcp6` and all of `127.0.0.0/8` in the port checks, `is_bombarda_command` with Python options that take an argument (`-W`, `-X`), a `doctor` warning when `config.toml` is readable by others, exit code 2 for unhandled exceptions (moved from M6-7), and the milestone review of `04-risks.md` (1)
- ☑ **M3-19** Run `doctor` through the signal handling of `run` and `list`, so SIGTERM and SIGHUP cancel its checks, end its child programs (M3-17, ADR-0053) and exit 128 + signal ([ADR-0024](adr/0024-session-end-rules-and-exit-codes.md)); it reverses ADR-0042 4a; before M3-8a (0.5)
- ☑ **M3-20** Register a Hypothesis settings profile in `tests/conftest.py` with `deadline=None`, loaded for every run: timing deadlines fail at random on a loaded machine (seen in `tests/domain/test_command_history.py`); before M3-8a (0.25)
- ☑ **M3-21** Crash attribution and re-issue, amending [ADR-0056](adr/0056-session-orchestrator-rules.md). Attribute a crash to the most recent command within the settle window whose target component appears in the stack frames of the crash, its causes included, with timing only as the fallback; after recovery, send again every command sent after the attributed one, not only those finished after the crash instant. Check: on Android 10 the blind run of the dummy app finds INT-04, whose intent can reach a dying app and be lost. On the Samsung A50, repeat the NAT-01 tap under load with all log buffers recorded: M3-10 saw one crash reported twice and never explained it, and one measured gap between the two signals (0.85 s) is close to the 1 s merge window of [ADR-0050](adr/0050-crash-sentinel-rules.md). Before the M3 exit tests. Found by M3-10 ([ADR-0061](adr/0061-blind-end-to-end-test.md)). Done in [ADR-0062](adr/0062-crash-attribution-and-reissue.md). The rule differs from this line: the most recent match alone was wrong too often, so intents to one component are also kept 1 s apart, and a crash that nothing matches is searched with all intents apart. The NAT-01 tap was not counted twice (1)
- ☑ **M3-22** Do not count a slow native crash twice: the two signals of a native crash or an ANR may be 3 s apart, and each is matched to the oldest counterpart, amending [ADR-0050](adr/0050-crash-sentinel-rules.md). Found by M3-10. Done in [ADR-0064](adr/0064-merge-window-per-kind.md); the check on the Samsung A50 is part of the M3 exit tests (0.25)

## M4 — Deterministic UI chaos
- ☐ **M4-1** uiautomator2 `ui_adapter` → `UINode`, following [ADR-0025](adr/0025-ui-tree-rules.md): password text dropped, configured values masked, one dump source per session, an empty `WebView` dumped again (1)
- ☐ **M4-2** Per-stack `tree_pruner`, with the opaque-screen test on the pruned tree (2)
- ☐ **M4-3** Structural `state_hasher`: no hash for opaque screens or the first WebView dump; settle the scroll and row traits against golden samples ([domain model §9.3](06-domain-model.md#93-open-questions-left-by-the-spike-outcomes)) (1)
- ☐ **M4-4** `NavigationGraph` + hash-guided random exploration, as the first `NavigatorPort` implementation (M4-9) (1.5)
- ☐ **M4-5** `concurrency_hammer` (1)
- ☐ **M4-6** `lifecycle_thrasher`: rotation, permissions, network, background (2). It also brings the process kill (`KillProcessCommand`), one of the vectors LIFE-02 needs: M3 ended without it, and the driver and the contracts of `DeviceDriver` and `CrashSentinel` expect it to fail until then
- ☐ **M4-7** Device state restore in `TEARDOWN` (also on exception/Ctrl-C), including what the UI dump agent left on the device (1)
- ☐ **M4-8** Spike S-05: cut the network without losing adb (0.5)
- ☐ **M4-9** `NavigatorPort` with `NavigationRequest` and `NavigationDecision` ([domain model §5.2](06-domain-model.md#52-arriving-later)); random exploration seeded per step is its first implementation (0.5)
- ☐ **M4-10** Add the M4 catalog entries and CTRL-02 … CTRL-04 to `fixtures/dummy-app/`. FORM-03 is an ANR, and [ADR-0062](adr/0062-crash-attribution-and-reissue.md) cannot match an ANR to its intent: Android raises it 5 s or more after its cause, outside the 5 s settle window of the match, so it is blamed by time, and of the intents sent before it only those of the last second or after the blamed command are sent again, which leaves out most of those sent while the app was blocked. Read in `domain/crash_attribution.py`, not verified on a device (1.5)
- ☐ **M4-11** Harvest candidate extra keys from the DEX string table the static mapper already reads and give them to the intent fuzzer, so INT-02-like crashes no longer depend on the key dictionary ([ADR-0051](adr/0051-intent-fuzzer-rules.md)). Also settle two findings of M3-10 that contradict that ADR ([ADR-0061](adr/0061-blind-end-to-end-test.md)): a comma in a list item reaches the app with a backslash before it, and a broadcast to a receiver that does not exist is read as delivered (1)
- ☐ **M4-12** Make recovery cheaper and revisit the recovery allowance rule ([ADR-0024](adr/0024-session-end-rules-and-exit-codes.md), [ADR-0056](adr/0056-session-orchestrator-rules.md)). Measured by M3-10 ([ADR-0061](adr/0061-blind-end-to-end-test.md)) on the dummy app: about 6 s of recovery for each crash, 86% of the time of a run; a 5-minute run takes 10 minutes and ends as inconclusive; in a 30-minute run about 22 of the 30 active minutes were recovery. The re-sending of M3-21 adds recovery time too. With M3-21 a 5-minute run reaches 366 of the 981 cases on the emulators and 338 on the Samsung A50 (732 and 528 before, many of which never ran), and 10 minutes of active time reach 817 on API 36 ([ADR-0062](adr/0062-crash-attribution-and-reissue.md)) (1)
- ☐ **M4-13** Build `fixtures/dummy-app/` in CI when it changes, as [ADR-0017](adr/0017-ci-pipeline.md) planned from M3: the emulator job installs the committed APK and nothing checks that it still comes from the sources ([ADR-0063](adr/0063-nightly-emulator-job.md)) (0.5)
- ☐ **M4-14** Decide whether the summary of a run reports the delay from each blamed intent to its crash and the crashes that precede their intent: [ADR-0062](adr/0062-crash-attribution-and-reissue.md) asks it of each device run, and only the device tests print it ([ADR-0063](adr/0063-nightly-emulator-job.md)) (0.5)

## M5 — AI navigation
- **M5-1** *Moved to M4-9* (`NavigatorPort`); the exchange format is part of M5-2. The ID is retired, not reused
- ☐ **M5-2** LiteLLM adapter implementing `NavigatorPort`: exchange format (pruned tree in, typed command out with a `secret` or `value` field), structured output and schema-constrained decoding, validation of every reply, retries, timeouts and limits per model (S-09) (2)
- ☐ **M5-3** `skill_loader` + selection by screen type (1)
- ☐ **M5-4** Writing the 4 skills (1.5)
- ☐ **M5-5** `INFILTRATING` / `EXPLORING` states, LLM navigation mode with intensity profiles ([ADR-0004](adr/0004-intensity-and-navigation-axes.md)) (1.5)
- ☐ **M5-6** Test credentials with placeholders (never sent to the LLM); configured values masked in all captured text and password text dropped, following [ADR-0021](adr/0021-masking-known-secrets.md) and [ADR-0025](adr/0025-ui-tree-rules.md); state the masking rule as "no configured value survives outside its placeholder" (a password `password` becomes `{{password}}`), leave no fragment of partly overlapping secrets (`xy` and `yz` in `xyz`), and mask the handler tracebacks the event bus logs (0.5)
- ☐ **M5-7** Token budget, cost estimate, personal data redaction with `--no-redact` and first-run warning ([ADR-0013](adr/0013-redaction-for-cloud-llms.md)) (1)
- ☐ **M5-8** Spike S-08: post-login emulator snapshots (0.5)
- ☐ **M5-9** Add the M5 catalog entries to `fixtures/dummy-app/`: login, WebView bridge, Canvas screen, BOOT-01 (1)

## M6 — Forensics & Report
- ☐ **M6-1** Chain of Responsibility pipeline (1)
- ☐ **M6-2** R8 retrace handler (`--mapping`). `retrace` applies a mapping of another build without a warning, so compare the `pg_map_id` of the mapping header with the `pg-map-id` of the R8 marker in `classes.dex` (spike S-10) (1)
- ☐ **M6-3** Source mapping handler (`--source`) (1)
- ☐ **M6-4** Severity classifier: the ADR-0020 rules (`classify`, `CrashGroup.severity`) landed with M3-8a ([ADR-0056](adr/0056-session-orchestrator-rules.md)); what is left is applying them in the forensic chain (M6-1) and revisiting the MEDIUM severity of an ANR during startup after the first end-to-end runs (domain model §3.5) (0.25)
- ☐ **M6-5** Forensic screenshots and logs at crash time (1)
- ☐ **M6-6** `file_reporter` + HTML/MD templates (`--save`, `--out`) (1.5)
- ☐ **M6-7** `--ci`: non-interactive mode and exit codes `0`, `1`, `2`, `3` and `128 + signal` ([ADR-0024](adr/0024-session-end-rules-and-exit-codes.md)). An `EXHAUSTED` session with zero executed commands is inconclusive and exits `3`, any other `EXHAUSTED` session exits `0` or `1` ([ADR-0026](adr/0026-sessions-with-nothing-to-try.md)). An unexpected exception must exit `2`, not Python's default `1`, which ADR-0024 reads as findings: the console script points to an entry point that maps it (moved to M3-18) (0.5)
- ☐ **M6-9** Add the obfuscated `release` variant with `mapping.txt` for R8-01 to `fixtures/dummy-app/` (0.5)

## M7 — Hardening & Release
- ☐ **M7-1** App pinning / foreground watchdog (`--no-pin`) (1)
- ☐ **M7-2** Battery temperature monitor with automatic pause (0.5)
- ☐ **M7-3** System package blocklist for fuzzing (0.5)
- ☐ **M7-4** `--polite` as best effort ([ADR-0023](adr/0023-polite-best-effort.md)): delay-only CONNECT proxy per host through `adb reverse`, `-http-proxy` on emulators started by Bombarda, pacing of Bombarda's own actions, a warning of what it does not cover, and the proxy saved, restored and repaired by the next run or `doctor` (2)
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
