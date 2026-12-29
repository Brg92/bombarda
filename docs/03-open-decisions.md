# Open Decisions

> Questions that emerged from reading the specification: inconsistencies, ambiguities and choices not yet made.
> Every closed decision becomes an ADR in [adr/](adr/). **B** = blocking for M1, **NB** = can wait.

| ID | Priority | Topic | Status |
|---|---|---|---|
| D-01 | B | Configuration file format | Closed → [ADR-0006](adr/0006-toml-configuration.md) |
| D-02 | B | Pydantic in the Domain Layer? | Closed → [ADR-0005](adr/0005-pure-domain-pydantic-in-adapters.md) |
| D-03 | B | Open source license | Closed → [ADR-0002](adr/0002-apache-2-0-license.md) |
| D-04 | NB | `.apks` / split APK support | Closed → [ADR-0009](adr/0009-package-formats.md) |
| D-05 | B | Semantics of `--blind` combined with `--maxima` | Closed → [ADR-0004](adr/0004-intensity-and-navigation-axes.md) |
| D-06 | NB | Default duration of the `light` profile | Closed → [ADR-0010](adr/0010-session-duration.md) |
| D-07 | B | Async vs synchronous libraries | Closed → [ADR-0008](adr/0008-async-core-thread-bridged-adapters.md) |
| D-08 | NB | What "reproducibility" means with an LLM | Closed → [ADR-0011](adr/0011-replay-and-rerun.md) |
| D-09 | NB | Parallel multi-device in v0.1? | Closed → [ADR-0012](adr/0012-single-device-per-session.md) |
| D-10 | NB | Privacy of data sent to cloud LLMs | Closed → [ADR-0013](adr/0013-redaction-for-cloud-llms.md) |
| D-11 | B | iOS placeholders in the repo | Closed → [ADR-0003](adr/0003-no-ios-placeholders.md) |
| D-12 | B | Where the test target app lives | Closed → [ADR-0007](adr/0007-test-target-app-in-repository.md) |
| D-13 | NB | Test credential handling | Closed → [ADR-0014](adr/0014-test-credential-handling.md) |
| D-14 | NB | Crash severity criteria | Closed → [ADR-0015](adr/0015-crash-severity-levels.md) |
| D-15 | NB | LLM input: UI tree only or screenshots too? | Closed → [ADR-0016](adr/0016-llm-input-text-first.md) |
| D-16 | B | CI pipeline: checks and phasing | Closed → [ADR-0017](adr/0017-ci-pipeline.md) |
| D-17 | NB | Default LLM model | Closed → [ADR-0018](adr/0018-no-default-llm.md) |
| D-18 | B | Testing strategy and coverage thresholds | Closed → [ADR-0019](adr/0019-testing-strategy.md) |
| D-19 | NB | Scope of `--polite` | Closed → [ADR-0023](adr/0023-polite-best-effort.md) |
| D-20 | NB | Crash classification rules | Closed → [ADR-0020](adr/0020-crash-classification-rules.md) |
| D-21 | NB | Masking known secrets in captured data | Closed → [ADR-0021](adr/0021-masking-known-secrets.md) |
| D-22 | NB | Chaos vectors per intensity profile | Closed → [ADR-0022](adr/0022-chaos-vectors-per-intensity.md) |
| D-23 | NB | Session end rules and exit codes | Closed → [ADR-0024](adr/0024-session-end-rules-and-exit-codes.md) |
| D-24 | NB | UI tree rules | Closed → [ADR-0025](adr/0025-ui-tree-rules.md) |
| D-25 | NB | Sessions with nothing to try | Closed → [ADR-0026](adr/0026-sessions-with-nothing-to-try.md) |
| D-26 | NB | Licenses of development-only dependencies | Closed → [ADR-0027](adr/0027-development-only-dependency-licenses.md) |
| D-27 | B | Fields of `SessionContext` before their types exist | Closed → [ADR-0029](adr/0029-session-context-grows-with-the-slices.md) |
| D-28 | NB | Negative durations | Closed → [ADR-0030](adr/0030-negative-durations.md) |
| D-29 | NB | Licenses of runtime dependencies | Closed → [ADR-0031](adr/0031-runtime-dependency-licenses.md) |
| D-30 | NB | Validation rules of the `run` flags | Closed → [ADR-0032](adr/0032-cli-flag-validation.md) |
| D-31 | NB | Android device detection rules | Closed → [ADR-0033](adr/0033-android-device-detection.md) |
| D-32 | NB | Configuration file loading | Closed → [ADR-0034](adr/0034-configuration-file-loading.md) |
| D-33 | NB | Automatic start of an emulator | Closed → [ADR-0035](adr/0035-emulator-autostart.md) |
| D-34 | NB | Composition root and platform factory | Closed → [ADR-0036](adr/0036-composition-root-and-platform-factory.md) |
| D-35 | NB | Third-party app listing and basic metadata | Closed → [ADR-0037](adr/0037-third-party-app-listing.md) |
| D-36 | NB | `list`, emulator start and signals in the command line | Closed → [ADR-0038](adr/0038-list-emulator-start-and-signals.md) |
| D-37 | NB | Checks of `doctor` and its exit code | Closed → [ADR-0039](adr/0039-doctor-checks-and-exit-code.md) |
| D-38 | NB | Install, launch and stop of the app | Closed → [ADR-0040](adr/0040-apk-install-launch-rules.md) |
| D-39 | NB | How the splits of an `.apks` archive are selected | Closed → [ADR-0041](adr/0041-apks-split-selection.md) |
| D-40 | NB | Devices that are not ready, the adb server port and one `aapt2` lookup | Closed → [ADR-0042](adr/0042-milestone-2-hardening.md) |
| D-41 | NB | Interactive choice of the device and the app | Closed → [ADR-0043](adr/0043-interactive-target-selection.md) |
| D-42 | NB | Android devices without USB access | Closed → [ADR-0044](adr/0044-devices-without-usb-access.md) |
| D-43 | NB | The command line as a package | Closed → [ADR-0045](adr/0045-command-line-package.md) |
| D-44 | NB | How the dummy app is built, and its M3 triggers | Closed → [ADR-0046](adr/0046-dummy-app-build-and-triggers.md) |
| D-45 | NB | How the static mapper reads an APK | Closed → [ADR-0047](adr/0047-static-mapper-reading-an-apk.md) |
| D-46 | NB | Crash signature and deduplication rules | Closed → [ADR-0048](adr/0048-crash-signature-rules.md) |
| D-47 | NB | Rules of the command history | Closed → [ADR-0049](adr/0049-command-history-rules.md) |
| D-48 | NB | Rules of the Android crash sentinel | Closed → [ADR-0050](adr/0050-crash-sentinel-rules.md) |
| D-49 | NB | Rules of the intent fuzzer | Closed → [ADR-0051](adr/0051-intent-fuzzer-rules.md) |
| D-50 | NB | How an installed app is mapped from its pulled files | Closed → [ADR-0052](adr/0052-mapping-an-installed-app.md) |
| D-51 | NB | How programs are run and stopped | Closed → [ADR-0053](adr/0053-how-programs-are-run-and-stopped.md) |
| D-52 | NB | Exit code of unexpected errors | Closed → [ADR-0054](adr/0054-exit-code-of-unexpected-errors.md) |
| D-53 | NB | Signals of `doctor` | Closed → [ADR-0055](adr/0055-signals-of-doctor.md) |
| D-54 | NB | Rules of the session orchestrator for the reduced state machine | Closed → [ADR-0056](adr/0056-session-orchestrator-rules.md) |
| D-55 | NB | End-of-run summary | Closed → [ADR-0057](adr/0057-end-of-run-summary.md) |
| D-56 | NB | How `run --blind` is wired to a session | Closed → [ADR-0058](adr/0058-wiring-the-blind-session.md) |
| D-57 | NB | How the `.apks` install is tested on a device | Closed → [ADR-0059](adr/0059-apks-device-test.md) |
| D-58 | NB | Advisories with no fixed release | Closed → [ADR-0060](adr/0060-unfixable-advisories.md) |
| D-59 | NB | How the blind session is tested end to end | Closed → [ADR-0061](adr/0061-blind-end-to-end-test.md) |
| D-60 | NB | Which command caused a crash, and what is sent again | Closed → [ADR-0062](adr/0062-crash-attribution-and-reissue.md) |
| D-61 | NB | How the device tests run on an emulator in CI | Proposed → [ADR-0063](adr/0063-nightly-emulator-job.md) |
| D-62 | NB | How far apart the two signals of a crash may be, and which is matched | Closed → [ADR-0064](adr/0064-merge-window-per-kind.md) |

---

### D-01 — Configuration file format
**Problem:** the specification says `--config` → default `~/.config/bombarda/config.toml`, but the repo includes `config.example.yaml` and the flag accepts "YAML/TOML".
**Options:** (a) TOML only (stdlib `tomllib`, consistent with `pyproject.toml`); (b) YAML only (already in the stack for skills); (c) both.
**Proposal:** (a) TOML for user configuration; YAML remains only for possible skill front-matter. Supporting two formats doubles tests and documentation.
**Outcome:** accepted — see [ADR-0006](adr/0006-toml-configuration.md).

### D-02 — Pydantic in the Domain Layer?
**Problem:** §4.A says "zero imports of external libraries" in the domain, but §4.C says the navigator returns "typed commands via Pydantic".
**Options:** (a) domain with `dataclasses(frozen=True)` + its own validation; Pydantic only in adapters (LLM, config) that map to the domain; (b) allow Pydantic as the single exception in the domain.
**Proposal:** (a). Keeps the Dependency Rule pure; the cost is an explicit mapping in the LLM adapter.
**Outcome:** accepted — see [ADR-0005](adr/0005-pure-domain-pydantic-in-adapters.md).

### D-03 — License
**Options:** MIT, Apache-2.0, GPL-3.0/AGPL.
**Considerations:** Apache-2.0 provides a patent clause and is compatible with androguard (Apache-2.0), uiautomator2 (MIT), LiteLLM (MIT). GPL would prevent integration into commercial tools (may or may not be desired).
**Proposal:** Apache-2.0.
**Outcome:** accepted — see [ADR-0002](adr/0002-apache-2-0-license.md).

### D-04 — `.apks` / split APK support
**Problem:** `.apks` is `bundletool` output; moreover in `-p` mode, apps installed from the Play Store are often split APKs (`pm path` returns several files).
**Questions:** do we require `bundletool` (Java) as a dependency? Do we also support `.xapk`/`.apkm`?
**Proposal:** v0.1 supports single `.apk` and splits via `adb install-multiple`; `.apks` via zip extraction of only the compatible splits. Verified in spike [S-02](05-spikes.md#s-02--split-apks).
**Outcome:** accepted — see [ADR-0009](adr/0009-package-formats.md).

### D-05 — `--blind` + `--maxima`
**Problem:** table §3.A presents the three profiles as mutually exclusive, but conceptually they are **two independent axes**: *intensity* (light/maxima) and *LLM use* (yes/no). `--blind -m` (full 30-min chaos without LLM) looks like a legitimate use case.
**Options:** (a) exclusive as per specification; (b) two orthogonal axes, `--blind` modifies the profile.
**Proposal:** (b). To be confirmed before designing the Strategies.
**Outcome:** accepted — see [ADR-0004](adr/0004-intensity-and-navigation-axes.md).

### D-06 — Default `light` duration
**Problem:** "3–5 minutes" in the description, default `3` in the flag table.
**Proposal:** fixed default of 3 minutes of bombardment + bootstrap/installation time not counted; "up to 5" if LLM exploration is still active? A precise rule is needed.
**Outcome:** accepted — see [ADR-0010](adr/0010-session-duration.md).

### D-07 — Async vs synchronous libraries
**Problem:** stack based on `asyncio`, but `adbutils`, `uiautomator2` and `androguard` are synchronous/blocking.
**Options:** (a) adapters wrapping calls in `asyncio.to_thread`; (b) logcat via native async subprocess (`asyncio.create_subprocess_exec`); (c) drop asyncio and use threads.
**Proposal:** (a)+(b): asynchronous ports, adapters delegating to threads; logcat as a true async stream. To be validated in spike S-01.
**Outcome:** accepted — see [ADR-0008](adr/0008-async-core-thread-bridged-adapters.md).

### D-08 — Reproducibility with an LLM
**Problem:** `--seed` makes deterministic chaos repeatable but not LLM responses.
**Proposal:** distinguish *replay* (exact re-execution of the recorded command ring buffer, independent of the LLM) from *rerun* (new session with the same seed). The report exposes the replay. Consider a future `bombarda replay <report>` subcommand.
**Outcome:** accepted — see [ADR-0011](adr/0011-replay-and-rerun.md).

### D-09 — Multi-device in v0.1
**Proposal:** v0.1 supports one device per run (`--device`). The architecture (no singletons, injected `SessionContext`) stays ready for parallelism. Parallel → v0.2.
**Outcome:** accepted — see [ADR-0012](adr/0012-single-device-per-session.md).

### D-10 — Data privacy toward cloud LLMs
**Problem:** UI trees and screenshots may contain real personal data (especially in `-p` mode with already authenticated sessions).
**Questions:** explicit warning on first run with a cloud provider? Masking of emails/numbers/tokens in text before sending? A `--redact` flag?
**Proposal:** heuristic redaction enabled by default with cloud models, can be disabled.
**Outcome:** accepted — see [ADR-0013](adr/0013-redaction-for-cloud-llms.md).

### D-11 — iOS placeholders
**Problem:** the repo structure includes empty `ios/*.py` files.
**Proposal:** do not create them (YAGNI). Extensibility is demonstrated by well-defined ports and by the `PlatformFactory`; iOS files are born when Phase 2 starts.
**Outcome:** accepted — see [ADR-0003](adr/0003-no-ios-placeholders.md).

### D-12 — Test target app
**Options:** (a) `fixtures/dummy-app/` in this repo (Gradle/Kotlin project); (b) separate repo; (c) use known-unstable open-source apps.
**Proposal:** (a) to have e2e tests versioned together with the tool, with prebuilt APKs published as release assets for those without Android Studio.
**Outcome:** accepted — see [ADR-0007](adr/0007-test-target-app-in-repository.md).

### D-13 — Test credentials
**Questions:** plaintext in the TOML config (with 600 permissions)? Environment variables? System keyring (`secretstorage`)?
**Proposal:** config + env override; never logged nor sent to the LLM (the LLM sees a `{{username}}` placeholder that the adapter substitutes at injection time).
**Outcome:** accepted — see [ADR-0014](adr/0014-test-credential-handling.md).

### D-14 — Crash severity
**Initial proposal:** `CRITICAL` (native crash / crash at launch / data loss), `HIGH` (FATAL EXCEPTION on a user flow), `MEDIUM` (ANR, crash only via malformed Intent), `LOW` (non-fatal logged exceptions, StrictMode warnings). To be discussed.
**Outcome:** accepted — see [ADR-0015](adr/0015-crash-severity-levels.md).

### D-15 — LLM input
**Options:** text UI tree only (cheap, works with small local models) vs tree + screenshot (needed for Flutter/canvas/games, requires vision models).
**Proposal:** text by default; screenshot as automatic fallback when the pruned tree is empty or uninformative and the model supports vision.
**Outcome:** accepted — see [ADR-0016](adr/0016-llm-input-text-first.md).

### D-16 — CI pipeline
**Problem:** the work plan only says "CI (GitHub Actions or equivalent)" in M1. Which checks run, when they start and which ones block a merge is not defined.
**Proposal:** no CI during M0 (documents only); the full pipeline starts with M1; end-to-end tests on an emulator from M3, nightly or on demand.
**Outcome:** accepted — see [ADR-0017](adr/0017-ci-pipeline.md).

### D-17 — Default LLM model
**Problem:** the specification makes Bombarda LLM-agnostic (`--model` in LiteLLM format, from config or environment) but defines no default model.
**Options:** (a) no implicit default; (b) a local default (Ollama); (c) a cheap cloud default.
**Proposal:** (a), with a recommended model documented after spike S-09.
**Outcome:** accepted — see [ADR-0018](adr/0018-no-default-llm.md).

### D-18 — Testing strategy
**Problem:** the work plan defines only a domain coverage threshold (≥ 90% at the end of M1). Test types per layer, overall thresholds and local tooling are not defined.
**Proposal:** test types per layer (property-based, fakes, contract, golden, snapshot, end-to-end), coverage thresholds on domain, overall and new code, pre-commit hooks, regression test per fix.
**Outcome:** accepted — see [ADR-0019](adr/0019-testing-strategy.md).

### D-19 — Scope of `--polite`
**Problem:** specification §8 requires a built-in anti-DoS mechanism. Spike S-06 showed that on a non-root device a proxy can pace new connections per host but cannot limit requests, and some clients ignore the system proxy.
**Options:** (a) best effort: delay-only CONNECT proxy, full coverage with `-http-proxy` on emulators started by Bombarda, pacing of Bombarda's own actions, safe teardown; (b) pace Bombarda's own actions only; (c) drop `--polite` from v0.1.
**Proposal:** (a).
**Outcome:** accepted — see [ADR-0023](adr/0023-polite-best-effort.md).

### D-20 — Crash classification rules
**Problem:** the severity criteria of ADR-0015 do not define "startup" or "crash loop", list a narrower user flow than the crash catalog expects, and give no order when several criteria match.
**Proposal:** an ordered rule list over three facts (trigger, startup, crash loop), with the highest severity winning across the occurrences of a crash.
**Outcome:** accepted — see [ADR-0020](adr/0020-crash-classification-rules.md).

### D-21 — Masking known secrets
**Problem:** a typed credential can reappear in UI trees, screenshots and logs; placeholders (ADR-0014) do not cover it and redaction (ADR-0013) is off for local models.
**Proposal:** mask the exact configured values in all captured text for every model, and never use screenshots of screens with a secret value or a password field.
**Outcome:** accepted — see [ADR-0021](adr/0021-masking-known-secrets.md).

### D-22 — Chaos vectors per intensity profile
**Problem:** ADR-0004 does not say which vectors `light` and `maxima` enable, and the specification would leave `light --blind` without Intent fuzzing.
**Proposal:** `light` = input fuzzing, rotation, non-destructive Intent fuzzing; `maxima` adds network cuts, permission revocation, process kill, concurrency hammer and full Intent fuzzing.
**Outcome:** accepted — see [ADR-0022](adr/0022-chaos-vectors-per-intensity.md).

### D-23 — Session end rules and exit codes
**Problem:** nothing says whether relaunches count toward `--duration`, when an app that cannot be restarted ends the session, what happens when the device is lost or `--wipe` meets a crash loop, how state corrupted during a run is exposed, or what `--ci` returns for a run that failed or was interrupted.
**Proposal:** a recovery allowance equal to `--duration`, a limit of 3 launches without a stable screen, one final cold start, end with a partial report on device loss, `--wipe` breaking one crash loop per session, and exit codes `0`, `1`, `2`, `3` and `128 + signal`. Code `3` is: inconclusive — the session ended before using its active-time budget for a reason other than a finding, an error, a signal or `EXHAUSTED` (for example: the app never reaches a stable screen, the session ends as `CRASH_LOOP` with no crash or ANR recorded, or the recovery allowance is exhausted). The report states the reason; on Android 11+ it includes the process exit reason from `exit-info`. A session ending as `EXHAUSTED` (every available vector and target tried before the budget is used) is a completed run: it exits `0` or `1` by its findings, never `3`.
**Outcome:** accepted — see [ADR-0024](adr/0024-session-end-rules-and-exit-codes.md).

### D-24 — UI tree rules
**Problem:** ADR-0016 leaves the "uninformative tree" threshold to spike S-07, which also showed that the first WebView dump is empty, that opaque screens share one state hash, that the two dump tools give different hashes and that dumps can expose password values.
**Proposal:** judge the tree instead of the UI stack; never hash or send the first WebView dump after a launch; do not count opaque screens as one visited state; one dump source per session; discard the text of password nodes and mask raw hierarchy XML like any captured text.
**Outcome:** accepted — see [ADR-0025](adr/0025-ui-tree-rules.md).

### D-25 — Sessions with nothing to try
**Problem:** ADR-0024 makes a session that ends as `EXHAUSTED` a completed run that exits `0` or `1`. A session that finds nothing to try at all (no target and no applicable vector, or an unreadable first screen) is also `EXHAUSTED`, so with `--ci` it exits `0` although the app was never exercised.
**Proposal:** an `EXHAUSTED` session with zero executed commands is inconclusive and exits `3`; any other `EXHAUSTED` session stays a completed run, exiting `0` or `1` by its findings.
**Outcome:** accepted — see [ADR-0026](adr/0026-sessions-with-nothing-to-try.md).

### D-26 — Licenses of development-only dependencies
**Problem:** ADR-0002 accepts permissive licenses and reviews LGPL and GPL case by case, but says nothing about weak (file-level) copyleft such as MPL-2.0. The CI license check of M1-2 found it in `hypothesis`, a development dependency chosen in ADR-0019.
**Options:** (a) permissive licenses only; (b) weak copyleft accepted for development-only dependencies, after review, one entry per package and license; (c) weak copyleft accepted everywhere.
**Proposal:** (b): nothing development-only is distributed with Bombarda, so its license puts no obligation on users; runtime dependencies keep the rules of ADR-0002.
**Outcome:** accepted — see [ADR-0027](adr/0027-development-only-dependency-licenses.md).

### D-27 — Fields of `SessionContext` before their types exist
**Problem:** the domain model gives `SessionContext` fields of types that arrive in later milestones (`history` and `crashes` in M3, `graph` and `screen` in M4), but backlog task M1-5 introduces the context in M1.
**Options:** (a) the context grows with the slices and holds only the fields whose types exist; (b) placeholder types for the missing fields; (c) define the missing types in M1; (d) postpone `SessionContext` to M3.
**Proposal:** (a).
**Outcome:** accepted — see [ADR-0029](adr/0029-session-context-grows-with-the-slices.md).

### D-28 — Negative durations
**Problem:** should durations (`setup_time`, `active_time`, `total_time`, `active_elapsed`) be rejected when negative? [Domain model §4](06-domain-model.md#4-domain-events) states only `total_time >= setup_time + active_time`, so a negative duration is accepted today by `SessionTimeout`, `SessionEnded` and `SessionContext`. These values are computed by the orchestrator, not taken from user input: a negative one would be a defect in Bombarda.
**Options:** (a) keep as is; (b) reject negative values on all duration fields, with §4 and a single shared test updated. `SessionContext` is mutable, so under (b) a check made when it is built does not cover later assignments.
**Proposal:** (b), in a small follow-up domain PR, recorded in an ADR.
**Outcome:** accepted — see [ADR-0030](adr/0030-negative-durations.md).

### D-29 — Licenses of runtime dependencies
**Problem:** the runtime tree of `adbutils`, the first runtime dependency (M2-1), holds two packages the license check rejects: `certifi` (MPL-2.0, required by `requests`), because ADR-0027 accepts MPL-2.0 for development-only dependencies alone, and `pillow` (MIT-CMU), a permissive license ADR-0002 does not list. The `adbutils` wheel also embeds an `adb` binary the check cannot see.
**Options:** (a) allow MIT-CMU and accept MPL-2.0 for runtime packages reviewed one by one, never executing the embedded `adb`; (b) drop `adbutils` and call the system `adb` through `subprocess`; (c) allow MPL-2.0 for every runtime dependency without review.
**Proposal:** (a).
**Outcome:** accepted — see [ADR-0031](adr/0031-runtime-dependency-licenses.md).

### D-30 — Validation rules of the `run` flags
**Problem:** the specification and the ADRs restrict some values of the `run` flags, but not what happens when two flags contradict each other, when a flag has no effect, or when a path or a number cannot be used.
**Options:** (a) refuse every contradictory or unusable input before the session starts; (b) warn and ignore; (c) check only what the domain objects enforce.
**Proposal:** (a).
**Outcome:** accepted — see [ADR-0032](adr/0032-cli-flag-validation.md).

### D-31 — Android device detection rules
**Problem:** the domain model gives `DeviceInfo` a `kind`, a `link` and a `rooted` flag without saying how the Android adapter finds them out, and ADR-0031 leaves to M2-1 how `adbutils` is kept away from its embedded `adb` binary, which it runs whenever the adb server cannot be reached and there is no working `adb` on `PATH`.
**Options:** for the binary: (a) check the server before using `adbutils`; (b) set `ADBUTILS_ADB_PATH`; (c) connections that never start a server, started by Bombarda with the system `adb`. For root: (a) uid 0 or an `su` binary on the shell `PATH`; (b) run `su`.
**Proposal:** (c), and (a) for root.
**Outcome:** accepted — see [ADR-0033](adr/0033-android-device-detection.md).

### D-32 — Configuration file loading
**Problem:** ADR-0006 names `pydantic-settings` although the precedence of the sources already lives in the CLI; the default path does not say how it reads with `XDG_CONFIG_HOME`; unknown keys, wrong types, blank values and unusable paths are not covered; and an endpoint written in the file for one model could receive the key of another provider.
**Options:** for the library: (a) `tomllib` and `pydantic`; (b) `pydantic-settings`. For the endpoint of the file: (a) a source of its own for each setting; (b) use it only with the model of the file.
**Proposal:** (a) for the library, (b) for the endpoint.
**Outcome:** accepted — see [ADR-0034](adr/0034-configuration-file-loading.md).

### D-33 — Automatic start of an emulator
**Problem:** specification §2.B asks for a headless emulator "if no physical device is present" and says nothing about which AVD, which options, when it is ready or who stops it; the backlog says "if no device". An emulator whose ports are taken keeps running without an error, so the serial chosen for it can be another emulator's.
**Options:** start when no physical device is present or when no device at all is ready; choose the AVD with a flag, a configuration key or an environment variable; trust the chosen port or check which process listens on it.
**Proposal:** start only when no device is ready; `BOMBARDA_AVD`, else the only AVD; trust and shut down only an emulator whose own process listens on its ports.
**Outcome:** accepted — see [ADR-0035](adr/0035-emulator-autostart.md).

### D-34 — Composition root and platform factory
**Problem:** the specification assembles the dependencies in `cli.py` through a `PlatformFactory` for the detected target, but only the `DeviceDriver` adapter exists, nothing says when the device is first contacted, and importing `adbutils` fails when `ANDROID_ADB_SERVER_PORT` is not a number.
**Options:** (a) a synchronous composition root in `cli.py` that does no I/O, a factory that exposes only existing adapters, the platform named by `--platform`, the Android adapter imported when first built, and `config.py` as a sibling layer of `infrastructure`; (b) a factory with every method of the domain model, the missing ones failing, and a platform detected from the device.
**Proposal:** (a).
**Outcome:** accepted — see [ADR-0036](adr/0036-composition-root-and-platform-factory.md).

### D-35 — Third-party app listing and basic metadata
**Problem:** backlog task M2-2 asks for the list of third-party apps with basic metadata, while `DeviceDriver.list_apps` returns package names only and the specification asks for no more. Neither says which apps are third-party or what the metadata are.
**Options:** (a) a domain value `InstalledApp` with version name and code, returned by `list_apps`; (b) keep `list_apps` and add a second port method for the metadata; (c) package names only, and amend the backlog.
**Proposal:** (a), for the apps that `pm list packages -3` shows for the current user.
**Outcome:** accepted — see [ADR-0037](adr/0037-third-party-app-listing.md).

### D-36 — `list`, emulator start and signals in the command line
**Problem:** nothing says whether `bombarda list` starts an emulator; the specification takes the first of several devices while ADR-0012 asks or fails; the `[emulator] avd` key of ADR-0035 is not defined; and `SIGTERM` or `SIGHUP` leave a started emulator running.
**Options:** for `list`: report only what is connected, or start an emulator; for several devices: fail and list them, or take the first; for signals: handlers of Bombarda for all three, or the `SIGINT` handling of `asyncio`, where a second Ctrl+C abandons the teardown.
**Proposal:** report only, fail and list them, and handlers of Bombarda for all three, with later signals ignored during the teardown.
**Outcome:** accepted — see [ADR-0038](adr/0038-list-emulator-start-and-signals.md).

### D-37 — Checks of `doctor` and its exit code
**Problem:** the specification asks that the tools, the USB permissions and the configured LLM endpoint "respond correctly", later decisions add checks, and nothing says which failures are errors, what `doctor` may contact or change, or how devices that are not ready reach it.
**Options:** (a) a read-only `doctor` over two new ports, errors only for what stops every session, and no request to a host other than this one; (b) a `doctor` that starts the adb server, tests the configured endpoint wherever it is and fails on any missing tool.
**Proposal:** (a).
**Outcome:** accepted — see [ADR-0039](adr/0039-doctor-checks-and-exit-code.md).

### D-38 — Install, launch and stop of the app
**Problem:** installing needs the manifest of an APK on the host, which no dependency reads; `Success` does not prove that a split set is complete (S-02); and the domain model does not say how an app is launched or what an install failure is.
**Options:** read manifests with `aapt2`, with an own binary XML reader or with `androguard`; launch with `start -W -S`, with `monkey` or without waiting.
**Proposal:** `aapt2`; check completeness before installing and the installed files afterwards; `cmd activity start -W -S` with a bounded wait.
**Outcome:** accepted — see [ADR-0040](adr/0040-apk-install-launch-rules.md).

### D-39 — How the splits of an `.apks` archive are selected
**Problem.** [ADR-0009](adr/0009-package-formats.md) installs `.apks` archives without bundletool, and [S-02](05-spikes.md#s-02--split-apks) requires the selection to read `toc.pb` and refuse what it does not know. Which code reads a protocol buffers file, how far the refusal goes, and what is read from the device were open.

**Options.** (1) A wire format decoder in the standard library with pinned field numbers; (2) the `protobuf` runtime and generated code.

**Proposal.** (1): no dependency, and every field is seen, so unknown ones can be refused. Refuse the whole archive on anything that narrows the choice of an APK in an unknown way, and read the device as `bundletool get-device-spec` does.

**Outcome (2026-12-11).** Closed → [ADR-0041](adr/0041-apks-split-selection.md).

### D-40 — Devices that are not ready, the adb server port and one `aapt2` lookup
**Problem:** `list` only warns about a device that is not ready; a bad `ANDROID_ADB_SERVER_PORT` ends `run` and `list` with a traceback or a message about a library; a device without permissions reads as `no`; `doctor` and the install look for `aapt2` in two ways; and ADR-0038 h does not hold for `doctor`.
**Options:** for `list`: show those devices in its answer, or improve the warnings; for a blank port: an error, or unset; for `aapt2`: one lookup, or two kept alike.
**Proposal:** in the answer, an error, and one lookup; amend ADR-0038 rather than change the signals of `doctor`.
**Outcome:** accepted — see [ADR-0042](adr/0042-milestone-2-hardening.md).

### D-41 — Interactive choice of the device and the app
**Problem:** the specification asks for an interactive choice of the app without saying what happens outside a terminal; a blocking read would not be interrupted by the signals that `run` handles; and nothing says how a run made by choosing is repeated.
**Options:** outside a terminal, refuse or read the pipe; read with a blocking call, on a thread or through the event loop; numbered lines with a filter, or an arrow-key menu with a new dependency.
**Proposal:** refuse, read through the event loop, numbered lines, and a printed command that repeats the run.
**Outcome:** accepted — see [ADR-0043](adr/0043-interactive-target-selection.md).

### D-42 — Android devices without USB access
**Problem:** the check of the USB permissions of `doctor` relies on the state `no permissions` of `adb`, and `adb` 37.0.3 was seen not to list such a device at all.
**Options:** (a) look for the ADB interface of the USB devices in sysfs and ask whether the node can be opened; (b) a list of vendor ids; (c) check that `udev` rules exist.
**Proposal:** (a), a heuristic of Linux, in `doctor` and `list`, as a warning.
**Outcome:** accepted — see [ADR-0044](adr/0044-devices-without-usb-access.md).

### D-43 — The command line as a package
**Problem:** §7 of the specification and [ADR-0036](adr/0036-composition-root-and-platform-factory.md) keep the command line and its composition root in one file, `cli.py`, which holds about 1,180 lines and seven concerns before the session loop of M3-8 is added to it.
**Options:** (a) keep one file; (b) a package with one module for each concern and the composition root in a module of its own; (c) a package with the composition root in its `__init__.py`.
**Proposal:** (b), with no contract between the modules of the package yet.
**Outcome:** accepted — see [ADR-0045](adr/0045-command-line-package.md).

### D-44 — How the dummy app is built, and its M3 triggers
**Problem:** ADR-0007 and the crash catalog describe the dummy app as a Kotlin/Gradle project whose APKs are release assets, while M3 needs only framework screens and the install test app of M2 showed a lighter way: Java built by a script, APK committed. Some M3 triggers also depend on the Android version (INT-04, ANR-01) or cannot be sent from adb as the catalog words them.
**Options:** (a) Java on framework APIs built by a standard-library script with the SDK tools and the NDK, APK committed with its checksum; (b) Kotlin/Gradle now; (c) for NAT-01, a prebuilt `.so` instead of compiling the C source.
**Proposal:** (a), with the C source compiled by the pinned NDK, each crash site crashing only on its catalogued trigger, and the triggers measured on Android 16 and 10; Gradle and Kotlin reconsidered with COMP-01 in M4.
**Outcome:** accepted — see [ADR-0046](adr/0046-dummy-app-build-and-triggers.md).

### D-45 — How the static mapper reads an APK
**Problem:** the static mapper (M3-1, M3-2) must read manifests, files and DEX of an app; the specification names `androguard`, which brings 37 packages, while `aapt2` is already required. The representation of deep links, the defaults of `exported`, the code namespaces and the UI stack heuristics are not specified.
**Options:** (a) `aapt2 dump xmltree`, `zipfile` and a minimal reader of the DEX string table, in the standard library; (b) `androguard`.
**Proposal:** (a), with deep links written one string per scheme, authority and path, stack heuristics on packaged files and DEX type names, and limits on what is read.
**Outcome:** accepted — see [ADR-0047](adr/0047-static-mapper-reading-an-apk.md).

### D-46 — Crash signature and deduplication rules
**Problem:** §2.5 of the domain model sketches the crash signature but leaves open which trace of a cause chain signs a crash, which compiler counters are removed, which frames are the application's, how native and ANR frames are written, what a group holds before M3-8, and the time window in which a stackless crash joins a traced group. The samples add two facts: the system record names the deepest cause that has frames, not the root cause, and the application frames of a native dump are managed methods inside the native backtrace.
**Options:** the root cause, the deepest trace with frames or the outer trace; a fixed list of rewrites or dropping every digit; managed frames of a native dump owned by the application or by their library; a group of `CrashOccurrence(event, signature)` or of plain events; the stackless merge per occurrence over the whole set, per group, or once on arrival.
**Proposal:** the deepest trace with frames, as `CrashInfo` does; a fixed list; owned by the application, written as the symbol; `CrashOccurrence(event, signature)`; per occurrence over the whole set, with a window of 30 s.
**Outcome:** accepted — see [ADR-0048](adr/0048-crash-signature-rules.md).

### D-47 — Rules of the command history
**Problem:** the domain model designs the command ring buffer but does not say how its entries are ordered when the host clock steps back, how a crash learns that its history is partial, or in what form an executed command becomes a replay step; `state_before` needs a type that arrives in M4.
**Options:** order by sequence alone, or by sequence and time; a truncation flag on the buffer, or a computation per crash; a record of an executed command now, or in the report (M6).
**Proposal:** sequence alone, a flag, and a strict record now, next to the record of a command; `state_before` waits for M4.
**Outcome:** accepted — see [ADR-0049](adr/0049-command-history-rules.md).

### D-48 — Rules of the Android crash sentinel
**Problem:** S-01, S-03 and the domain model fix what the sentinel reads and yields but not the rule that merges a log report and a system record, when an event is yielded, how a line that names no package is attributed, the timestamp form, how a gap reaches the application (left open by §5.1) or what M3 enriches. The golden samples add facts: the report and the record are under 0.4 s apart (an ANR record comes 0.2 to 0.7 s before its report), the PID of a native record is the system server's, and dropbox and `exit-info` print the device's local time.
**Options:** one-to-one matching by kind, process and a 1 s window, or by PID alone, or by time alone; yield when matched or after a grace, or twice, or at the end; attribute by PID through process-start records, by tag or by `--uid`; epoch, year with UTC, or default timestamps; `CrashWatch.events()` yielding gaps, a second iterator or a callback; enrich ANR stacks and gaps, or more, or nothing; a `background_kinds` set in the contract harness, a quieter fixture app or changed assertions.
**Proposal:** one to one in a 1 s window with the PID, and for Java the error type, as further conditions where real, yield on a match or after a 2 s grace, attribution by process name and by PID, epoch timestamps of the device clock, `CrashEvent | CaptureGap` from `events()`, enrichment of ANR stacks (dropbox) and of gaps (`exit-info`) only, and `background_kinds` in the harness.
**Outcome:** accepted — see [ADR-0050](adr/0050-crash-sentinel-rules.md).

### D-49 — Rules of the intent fuzzer
**Problem:** M3-6 needs a seeded, resumable generator of `SendIntentCommand`s and their Android execution. Open: where the generator lives (the specification's tree puts it in the Android infrastructure), how a sequence is ordered and resumed, which mutations make the catalogue and where the non-destructive set of ADR-0022 ends, how extra keys are found when the manifest has none, which sizes and characters are refused, how every argument is kept out of the device shell, and whether MIME types are mutated although `IntentSpec` has no field for them.
**Options:** (a) the generator in the domain, or in `platforms/android/scripts/`; (b) positions derived from `Seed.derive` with a systematic pass and a random phase, or random draws only; (c) a closed list of named mutations, or a free-form fuzzer; (d) a dictionary of keys, or harvesting from the DEX string table now; (e) bounds on generated values and refusals in the driver; (f) a pure builder with one quoting point in the transport; (g) a MIME mutation with a new record version, or none.
**Proposal:** the pure generator in the domain; a SHA-256 stream indexed by position, a systematic pass in a seeded order and then a random phase; a closed catalogue with the safe/full boundary of ADR-0051; a key dictionary; 16 KiB values and a 64 KiB command; the builder and one `shlex.quote` point; no MIME mutation.
**Outcome:** accepted — see [ADR-0051](adr/0051-intent-fuzzer-rules.md).

### D-50 — How an installed app is mapped from its pulled files
**Problem:** in `-p` mode `fetch_artifact` copies the installed set of the app (M2-6), and the static mapper reads an `AppArtifact`. Nothing says how long the pulled files live, where they go, what is checked on the result, what happens on a full disk or on a cancellation, or whether the session sees an event. The set must be given whole: the native libraries are only in the ABI split (S-02).
**Options:** a plain function that removes the files when it returns, or a context manager that keeps them for the session; a private directory under `TMPDIR`, or a cache under `~/.cache/bombarda`; trust `pm path`, or check the package of the metadata; no size check, or one before the copy; remove the directory on cancellation, or wait for the worker threads; a new domain event, or a log line.
**Proposal:** a plain function over a private `TMPDIR` directory removed on success, failure and cancellation; the package of the metadata must be the requested one; no size check, with a hint on a full disk; no new event.
**Outcome:** accepted — see [ADR-0052](adr/0052-mapping-an-installed-app.md).

### D-51 — How programs are run and stopped
**Problem:** every program of the Android transport runs with `subprocess.run` in a worker thread, which a stop signal cannot cancel: `asyncio.run` waits for it, and a timeout kills only the direct child, so a grandchild stays behind. The session loop and the crash sentinel need a dependable way to stop a program the moment the session is cancelled.
**Options:** blocking transports with a cancellation bridge, or asyncio subprocesses and async transports; a session and a group signal for each program, or the direct child only; 2 s of grace for all programs, or longer for `adb install-multiple`; `adb start-server` like the others, or without a group signal.
**Proposal:** blocking transports and a bridge (`run_blocking`) that reaches the runner through a `ContextVar`; a session of its own for each program and SIGTERM, then SIGKILL, to its group; 2 s for all; `adb start-server` without a session and a group signal; timeouts and errors unchanged, a cancellation never an error.
**Outcome:** accepted — see [ADR-0053](adr/0053-how-programs-are-run-and-stopped.md).

### D-52 — Exit code of unexpected errors
**Problem:** ADR-0024 reads exit code `1` as findings and `2` as a tool error, but an exception that no command catches ends the process with Python's default `1`, so a bug in Bombarda looks like a crash found in the app under test and a `--ci` job reports a finding that does not exist.
**Options:** (a) a wrapper entry point `bombarda.cli:main` that prints Typer's traceback and exits `2`, plus a `__main__` module; (b) the same wrapper with one escaped line and a debug flag for the traceback; (c) leave `1` and document it.
**Proposal:** (a): only an unexpected `Exception` is mapped; `typer.Exit`, `SystemExit`, Ctrl-C (`130`) and the `128 + n` signal codes pass through untouched.
**Outcome:** accepted — see [ADR-0054](adr/0054-exit-code-of-unexpected-errors.md).

### D-53 — Signals of `doctor`
**Problem:** since ADR-0053 every program runs in a session of its own, so a SIGTERM or a hangup of the terminal reaches Bombarda and not the program; `doctor` handles only SIGINT, so on the other two it dies with the default action and leaves `retrace --version` or `java -version` running for up to 30 s. ADR-0042 4a and ADR-0039 left `doctor` out of ADR-0038 h because it had nothing to tear down.
**Options:** (a) `doctor` runs through `run_async`, or a handler of its own for two signals; (b) accept the logging of `run_async`, or filter it; (c) print `Interrupted by SIGINT` on Ctrl+C, or stay silent; (d) keep the default effect of a signal before the asynchronous work, or handle it; (e) a signal after the checks wins over the report, or the report wins.
**Proposal:** `run_async`, no new helper; accept its logging; print the line; keep the default effect before the work; the signal wins over the result.
**Outcome:** accepted — see [ADR-0055](adr/0055-signals-of-doctor.md).

### D-54 — Rules of the session orchestrator for the reduced state machine
**Problem:** M3-8a builds the machine of the state machine document for `--blind`, and the design leaves open how it reads the device clock, where it keeps the crash facts, severity and groups (ADR-0029 keys the groups by digest, which can merge two packages), what a failed command is, how the endless intent fuzzer meets "vectors spent", and how the session is interrupted and ended.
**Options:** (a) a slice of small modules, a context grown with `occurrences`, `crashes` and `gaps`, a `device_time` port method, facts and severity in the domain, groups built once in `TEARDOWN`; (b) one large orchestrator class and live groups; (c) no device clock offset and severity left to M6-4.
**Proposal:** (a). The groups are a tuple in the order of `group_crashes`, not a mapping keyed by digest. A refused intent does not count as a failed command. The final decisions are in the ADR.
**Outcome:** accepted — see [ADR-0056](adr/0056-session-orchestrator-rules.md).

### D-55 — End-of-run summary
**Problem:** the work plan promises a "Rich summary" at the end of a run, but `rich` is not a dependency, ADR-0038 kept `list` in plain text, and the groups of crashes are final only at session end, so the text, its inputs and its content are not fixed.
**Options:** (a) plain text built by a pure function from the context, the end event and the outcome of the session; (b) Rich now.
**Proposal:** (a): one line for each item, outside text escaped, no message, raw report or device instant, the seed last; severity from `CrashGroup.severity`; coverage, the vectors left out and refused intents said when they apply; no clock offset.
**Outcome:** accepted — see [ADR-0057](adr/0057-end-of-run-summary.md).

### D-56 — How `run --blind` is wired to a session
**Problem:** M3-8b connects the orchestrator of ADR-0056 to the command line, and the pieces do not fit as they are: a second stop signal never reaches the session, blocking adb socket calls cannot be cancelled, an unexpected error leaves the session unmasked and without its findings, a started emulator has no `DeviceInfo`, and a `.apks` archive cannot be analyzed on the host.
**Options:** (a) a use case in `application/`, signals offered to `interrupt()` while the session runs, sockets shut down on a stop, errors masked and turned into an outcome, the installed package mapped after `--apk`; (b) the flow in the command module, plain cancellation and the errors caught by the command line.
**Proposal:** (a).
**Outcome:** accepted — see [ADR-0058](adr/0058-wiring-the-blind-session.md).

### D-57 — How the `.apks` install is tested on a device
**Problem:** M3-14 turns check 4b of the M2 exit tests into an opt-in device test. The archive can be a committed fixture or be built by the test, and the set of splits expected on an unknown device and the meaning of "the app starts" are open.
**Options:** (a) a committed archive with its checksum, the adapter's selector as the oracle with invariants of its own, a launch followed by the crash buffer; (b) an archive built by the test with bundletool, compared with `bundletool extract-apks`.
**Proposal:** (a).
**Outcome:** accepted — see [ADR-0059](adr/0059-apks-device-test.md).

### D-58 — Advisories with no fixed release
**Problem:** `pip-audit` is a required check, and CVE-2026-137940 in Pillow, a transitive dependency, has no release that fixes it, so every pull request is blocked.
**Options:** (a) wait; (b) ignore advisories one by one under conditions; (c) make the job optional.
**Proposal:** (b), only for a transitive dependency with no fix released and no reachable use, each listed in the ADR with its review trigger.
**Outcome:** accepted — see [ADR-0060](adr/0060-unfixable-advisories.md).

### D-59 — How the blind session is tested end to end
**Problem:** M3-10 tests `run --blind` on the dummy app, but ANR-01, NAT-01 and FLOOD-01 have only buttons and M3 taps nothing, the default duration may not reach INT-02, and `run` records no command that a test could compare.
**Options:** (a) the real command for the entries an intent reaches, the sentinel with taps for the three buttons, the order of a seed read through the driver; (b) taps during a live session; (c) exported triggers or a tap vector in M3.
**Proposal:** (a).
**Outcome:** accepted — see [ADR-0061](adr/0061-blind-end-to-end-test.md).

### D-60 — Which command caused a crash, and what is sent again
**Problem:** a crash was blamed on the last command sent, and intents sent to a dying app were lost, so severity and history could be wrong and INT-04 could be missed.
**Options:** (a) the most recent command whose component the stack names; (b) the earliest; (c) (a) with intents to one component kept 1 s apart; (d) a pause after every intent.
**Proposal:** (c), and send again everything after the blamed command.
**Outcome:** accepted — see [ADR-0062](adr/0062-crash-attribution-and-reissue.md).

### D-61 — How the device tests run on an emulator in CI
**Problem:** ADR-0017 asks for a nightly emulator job from M3 and says neither how the emulator is started, which images it uses, what runs, nor what is kept of a run.
**Options:** (a) a hosted runner with `android-emulator-runner`; (b) a hosted runner with our own steps; (c) a self-hosted runner.
**Proposal:** (a).

### D-62 — How far apart the two signals of a crash may be, and which is matched
**Problem:** the log report and the system record of a native crash were 0.95 s apart on a loaded Samsung A50, close to the 1 s merge window, and one crash of M3-10 was counted twice.
**Options:** (a) 1 s for Java, 3 s for native and ANR; (b) 2 s for native only; (c) one wider window for all kinds.
**Proposal:** (a), with each signal matched to the oldest counterpart, waiting or already returned alone.
**Outcome:** accepted — see [ADR-0064](adr/0064-merge-window-per-kind.md).
