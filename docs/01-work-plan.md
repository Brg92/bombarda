# Work Plan — Bombarda v0.1

> Status: **active**. Milestone 0 was closed by the maintainer on 2026-12-09, Milestone 1 on 2026-12-10 and Milestone 2 on 2026-12-12. Decisions are recorded as ADRs ([adr/](adr/), ADR-0001 … ADR-0062 and ADR-0064); the architecture spikes S-01, S-03, S-06, S-07 and S-09 are done ([05-spikes.md](05-spikes.md)); the crash catalog, domain model, state machine and disclaimer are written. Milestone 1 delivered the toolchain, required CI, the pure domain, the minimal ports, the event bus, the architecture contracts and the golden samples. Milestone 2 delivered `doctor`, `list`, device enumeration, the automatic start of a headless emulator, the install of an APK, of the splits of a device and of an `.apks` archive, the interactive choice of the device and the app, and the configuration file. Milestone 3 (blind end-to-end) is next.

References: [Specification](00-specification.md) · [Backlog](02-backlog.md) · [Open decisions](03-open-decisions.md) · [Risks](04-risks.md) · [Spikes](05-spikes.md) · [ADR](adr/)

---

## 1. Guiding principle: vertical slices, not horizontal layers

The original roadmap (§9 of the specification) proceeds **layer by layer**: first the whole domain, then the whole CLI, then all the Android adapters, then the AI. The risk is reaching the end without ever having seen a crash captured end-to-end.

Proposal: reorder the work into **vertical slices**, each of which produces a runnable and useful command:

1. `bombarda doctor` / `bombarda list` → first tangible value, validates the `adb` integration.
2. `bombarda -p <pkg> --blind` → first crash captured **without an LLM** (Intent fuzzing + logcat sentinel).
3. Deterministic UI chaos (`concurrency_hammer`, `lifecycle_thrasher`) on top of a normalized UI tree.
4. AI navigation (`light` / `--maxima` profiles).
5. Forensics + on-disk report (`--save`).

`--blind` mode thus becomes the **first MVP**, because it is the simplest to make work end-to-end and does not depend on LLM cost/latency. The architecture (domain/ports/adapters) is built *incrementally*, adding only the ports the current slice needs.

---

## 2. Milestones

| # | Milestone | Goal | Verifiable output | Depends on |
|---|---|---|---|---|
| **M0** | Decision foundations | Close open decisions and technical spikes | Accepted ADRs, documented spikes, updated plan | — |
| **M1** | Skeleton & minimal Domain | Repo, toolchain, core entities, event bus | `uv run pytest` green, `ruff` clean, CI active | M0 |
| **M2** | Device reconnaissance | Base Android driver, `doctor`, `list` | `bombarda doctor` and `bombarda list` working on a physical device and an emulator | M1 |
| **M3** | Blind end-to-end | `static_mapper`, `intent_fuzzer`, `sentinel`, terminal summary | `bombarda -p <target-app> --blind` detects the known crashes of the test app | M2 |
| **M4** | Deterministic UI chaos | `ui_adapter` + `tree_pruner` + `state_hasher`, `NavigatorPort` with random exploration, `concurrency_hammer`, `lifecycle_thrasher` | Form, race and lifecycle crashes of the test app detected in `--blind` (`--maxima` for those that need its vectors) | M3 |
| **M5** | AI navigation | `skill_loader`, 4 skills, LiteLLM adapter for `NavigatorPort`, full FSM | `light` profile gets past the test app's login and reaches deep screens | M4 |
| **M6** | Forensics & Report | Chain of Responsibility pipeline, retrace, `--save`, HTML/MD report, `--ci` | Reproducible report with command ring buffer and deobfuscated stacktrace | M3 (can run in parallel with M4/M5) |
| **M7** | Hardening & Release v0.1 | Device safety, `--polite`, documentation, packaging | Working `pipx install`, complete README, `v0.1.0` tag | M5, M6 |

```text
M0 ─► M1 ─► M2 ─► M3 ─┬─► M4 ─► M5 ─┐
                      └─► M6 ───────┴─► M7
```

**Estimates.** The person-days in the [backlog](02-backlog.md) are a reference, not a commitment. The actual time spent on M0 and M1 is recorded when each closes, and the estimates of M2 and later are recalibrated from it before M2 starts. M0: 2026-12-07 → 2026-12-09, about 2 calendar days; executed largely by automated sessions; maintainer time went to decisions, reviews and merges. M1: 2026-12-09 → 2026-12-10, about 1 calendar day against 6.5 estimated person-days; same execution model as M0. M2: 2026-12-10 → 2026-12-12, about 2 calendar days against 11.5 estimated person-days; the code took much less than estimated, 18 pull requests (#35 to #52) merged on 2026-12-10 and 2026-12-11, while the exit tests needed the maintainer's hands on a phone and the tasks M2-13 to M2-15, 2.5 of the 11.5 person-days, were added during the milestone. Recalibration for M2 and later: the person-days stay as a measure of relative size and are not scaled, because the speed-up observed in M0 and M1 applies to code and documents, while M2 onwards add manual tests on a physical device and an emulator that automated sessions do not shorten.

---

## 3. Milestone Details

### M0 — Decision foundations
- Answer the questions in [03-open-decisions.md](03-open-decisions.md) and turn the answers into ADRs.
- Run the architecture spikes S-01, S-03, S-06, S-07 and S-09 in [05-spikes.md](05-spikes.md) (manual `adb` experiments, no product code) *(done)*; the other spikes run at the start of the milestone that needs them.
- Define the **test target app** (see §4): without it no milestone is verifiable *(crash catalog done)*.
- Choose the license and write the final disclaimer *(done)*.
- Design the [domain model](06-domain-model.md) and the [session state machine](07-state-machine.md), and reconcile them with the spike outcomes *(done)*.
- **Exit:** every *blocking* decision has an ADR in `Accepted` status, the architecture spikes are documented, and the test app crash catalog, domain model and state machine are designed. All are in place; the maintainer declares M0 closed.

### M1 — Skeleton & minimal Domain
- `pyproject.toml` (uv), ruff, pyright strict, pytest + Hypothesis, coverage thresholds, pre-commit hooks ([ADR-0019](adr/0019-testing-strategy.md)).
- CI on GitHub Actions with the checks of [ADR-0017](adr/0017-ci-pipeline.md), set as required status checks on `main`.
- Domain, standard library only ([ADR-0005](adr/0005-pure-domain-pydantic-in-adapters.md)): `UINode`, `AppMetadata`, `CrashEvent`, `ActionCommand` (+ subtypes), `Secret`, `SessionContext`, domain events.
- Minimal ports: `DeviceDriver`, `CrashSentinel`, `StaticAnalyzer` (the others arrive with the slices that use them).
- Asynchronous event bus with tests.
- Review by hand and commit the golden samples collected in spikes S-01, S-03 and S-07 (no personal data, see [05-spikes.md](05-spikes.md)); S-09's scripts and logs stay outside the repository.
- **Exit:** coverage ≥ 90% on `domain`, ≥ 80% overall and on new code; import-linter contracts green; CI required on `main`. All are in place; the maintainer declared M1 closed on 2026-12-10.

### M2 — Device reconnaissance
- `AndroidDriver` (adbutils): device enumeration, physical vs emulator, root info, SDK version; raw device calls isolated in `infrastructure/platforms/android/transport/` ([ADR-0019](adr/0019-testing-strategy.md)).
- `bombarda list`: devices + third-party apps.
- `bombarda doctor`: checks for `adb`, `aapt2`, `retrace`, udev permissions, configured LLM model and endpoint, suggesting a local model when Ollama is detected ([ADR-0018](adr/0018-no-default-llm.md)); Java, required by R8 `retrace` for `--mapping` (17 or later, spike S-10) and by the optional `bundletool` fallback.
- Interactive selection when no target or device is given; one device per session ([ADR-0012](adr/0012-single-device-per-session.md)).
- Install from `--apk` (single `.apk`, device splits, `.apks` without `bundletool`, [ADR-0009](adr/0009-package-formats.md)) and app launch.
- **Exit:** manual tests documented on 1 physical device + 1 emulator, in [08-manual-tests.md](08-manual-tests.md#milestone-2--device-reconnaissance). All are in place; the maintainer declared M2 closed on 2026-12-12.

### M3 — Blind end-to-end
- `static_mapper`: exported components, intent filters, deep links, stack detection (Flutter/RN/Compose/WebView).
- `sentinel`: two signals merged into one `CrashEvent` per crash: the log stream (FATAL EXCEPTION, ANR, native crash, with stack; plus non-fatal logged exceptions and StrictMode violations as LOW per [ADR-0015](adr/0015-crash-severity-levels.md)) and the system's `events` records (`am_crash`, `am_anr`), which keep counting when the app floods the log (S-01). Stream restart from the last timestamp, no PID filter, dropbox and `exit-info` as enrichment only (S-03). Basic deduplication.
- Check the device-to-host clock conversion and the 5 s settle window on a physical device (SM-1, SM-12 of the [state machine](07-state-machine.md)).
- `intent_fuzzer`: deterministic generation with `--seed`.
- Command ring buffer.
- `--blind` navigation mode combined with the `light` / `maxima` intensity profiles ([ADR-0004](adr/0004-intensity-and-navigation-axes.md)) + reduced FSM (`BOOTSTRAP → STRESSING → RECOVERING → TEARDOWN`).
- Rich summary at end of run, with active, setup and total time ([ADR-0010](adr/0010-session-duration.md)).
- Golden tests on the logcat and tombstone samples collected in spikes S-01 and S-03.
- Nightly end-to-end job on an Android emulator ([ADR-0017](adr/0017-ci-pipeline.md)).
- **Exit:** INT-01, INT-02, INT-04, INT-05, DL-01, DL-02, ANR-01, NAT-01, FLOOD-01, LOW-01 and LOW-02 of the [crash catalog](../fixtures/dummy-app/CRASH-CATALOG.md) are detected and deduplicated in `--blind`. `light` runs the non-destructive Intent fuzzing; an entry that needs the full set runs with `--maxima` ([ADR-0022](adr/0022-chaos-vectors-per-intensity.md); the boundary is set with M3-6). Amended by [ADR-0061](adr/0061-blind-end-to-end-test.md): ANR-01, NAT-01 and FLOOD-01 have only buttons, so in M3 they are detected and deduplicated by the session's sentinel on a device, and blind navigation finds them from M4.

### M4 — Deterministic UI chaos
- `ui_adapter` (uiautomator2) → `UINode`, following [ADR-0025](adr/0025-ui-tree-rules.md): password text dropped, configured values masked, one dump source per session, an empty `WebView` dumped again; cleanup of what the dump agent leaves on the device.
- `tree_pruner` per stack (Views/XML, Compose; Flutter/WebView best-effort); opaque screens recognized from the pruned tree.
- Structural `state_hasher` (no hash for opaque screens or the first WebView dump).
- `NavigatorPort` ([domain model §5.2](06-domain-model.md#52-arriving-later)), introduced here with random exploration as its first implementation.
- `concurrency_hammer`, `lifecycle_thrasher` (rotations, permission revocation, network, background).
- `NavigationGraph` populated by hash-guided random exploration (no LLM).
- **Exit:** the entries below are detected with no findings on CTRL-01 ... CTRL-04; token reduction measured on UI trees. Following [ADR-0022](adr/0022-chaos-vectors-per-intensity.md), `light --blind` must detect FORM-01 … FORM-03, LIFE-01 and COMP-01, and `--blind --maxima` must detect RACE-01, RACE-02, WIN-01, LIFE-02, PERM-01, NET-01 and SER-01, which need the `maxima` vectors (concurrency, process kill, permission revocation, network).

### M5 — AI navigation
- LiteLLM adapter implementing `NavigatorPort` (introduced in M4): structured output with a `secret` or `value` field for typed text, schema-constrained decoding where the provider offers it, validation of every reply at the adapter boundary (S-09).
- `skill_loader` + the 4 skills.
- `INFILTRATING` / `EXPLORING` states; LLM navigation mode combined with the intensity profiles ([ADR-0004](adr/0004-intensity-and-navigation-axes.md)).
- UI tree text first, screenshot fallback for an opaque screen ([ADR-0016](adr/0016-llm-input-text-first.md), [ADR-0025](adr/0025-ui-tree-rules.md)); no implicit default model ([ADR-0018](adr/0018-no-default-llm.md)).
- Test credentials from config with placeholders toward the LLM ([ADR-0014](adr/0014-test-credential-handling.md)); configured values masked in everything captured ([ADR-0021](adr/0021-masking-known-secrets.md), [ADR-0025](adr/0025-ui-tree-rules.md)); redaction for cloud models ([ADR-0013](adr/0013-redaction-for-cloud-llms.md)).
- Token budget / estimated cost at end of run.
- **Exit:** with a local model (Ollama) and a cloud one, the `light` profile gets past the login and detects AUTH-01, WEB-01 and BOOT-01; OPQ-01 is detected with a vision-capable model. S-09 found the local vision model usable but weak on a canvas screen, and tried no cloud model: whether OPQ-01 is required with a local model is to be confirmed at the start of M5.

### M6 — Forensics & Report
- Pipeline: `Deduplication → RetraceDeobfuscation → SourceCodeMapper → SeverityClassifier`.
- Severity levels of [ADR-0015](adr/0015-crash-severity-levels.md) and the rules of [ADR-0020](adr/0020-crash-classification-rules.md); `--ci` exit codes `0`, `1`, `2`, `3` and `128 + signal` per [ADR-0024](adr/0024-session-end-rules-and-exit-codes.md); evidence from dropbox, tombstones and `exit-info` added to the crashes already counted (S-03).
- `--mapping`, `--source`, `--save`, `--out`, `--ci` (exit code).
- Jinja2 HTML/Markdown templates with screenshots, logs and replay steps from the command ring buffer ([ADR-0011](adr/0011-replay-and-rerun.md)); snapshot tests on the output.
- **Exit:** R8-01 is shown with source file and line after retrace.

### M7 — Hardening & Release
- App pinning, battery temperature monitoring, system package blocklist.
- `--polite` as best-effort traffic pacing ([ADR-0023](adr/0023-polite-best-effort.md)), with the proxy restored in `TEARDOWN` and repaired by the next run or `doctor` if a run died.
- `--wipe`, `--no-pin`.
- README, contributor guide, examples, `pipx` packaging.
- **Exit:** `v0.1.0` tag.

---

## 4. Test target app ("The Dummy")

We need an Android app **that we own**, deliberately fragile, containing known and catalogued crashes. It is the test bench for every milestone and the fixture for end-to-end tests. Its requirements and the full list of catalogued crashes and precision controls are in [fixtures/dummy-app/CRASH-CATALOG.md](../fixtures/dummy-app/CRASH-CATALOG.md).

It lives in `fixtures/dummy-app/` in this repository ([ADR-0007](adr/0007-test-target-app-in-repository.md)).

---

## 5. Definition of Done (for every task)

- Respects the Dependency Rule (no outward imports from `domain`).
- Tests as defined in [ADR-0019](adr/0019-testing-strategy.md), meeting the coverage threshold on new code; every bug fix adds a regression test.
- `ruff` and `pyright` (strict) clean.
- Behavior documented (CLI help or docs) when visible to the user.
- Manually verified on the target app when it touches the device.
- Delivered through a Pull Request made of small, self-contained, easy-to-review commits. Large milestones are split into several PRs, each a coherent reviewable step.

---

## 6. Out of scope for v0.1

- iOS (only the port design must make it possible; **no placeholder files**, see [ADR-0003](adr/0003-no-ios-placeholders.md)).
- Phase 2 (vulnerability discovery).
- Parallel execution on multiple devices (ports and `SessionContext` must allow it, but the command is not in v0.1 — see [ADR-0012](adr/0012-single-device-per-session.md)).
- `bombarda replay <report>` ([ADR-0011](adr/0011-replay-and-rerun.md)); candidates are listed in the backlog under "Later".
- Graphical interface.
