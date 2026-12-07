# Work Plan — Bombarda v0.1

> Status: **DRAFT for discussion**. No code is to be written until Milestone 0 is closed
> (decisions made in [03-open-decisions.md](03-open-decisions.md), spikes completed in [05-spikes.md](05-spikes.md)).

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
| **M4** | Deterministic UI chaos | `ui_adapter` + `tree_pruner` + `state_hasher`, `concurrency_hammer`, `lifecycle_thrasher` | Race/lifecycle crashes of the test app detected in `--blind` | M3 |
| **M5** | AI navigation | `NavigatorPort`, `skill_loader`, 4 skills, LiteLLM adapter, full FSM | `light` profile gets past the test app's login and reaches deep screens | M4 |
| **M6** | Forensics & Report | Chain of Responsibility pipeline, retrace, `--save`, HTML/MD report, `--ci` | Reproducible report with command ring buffer and deobfuscated stacktrace | M3 (can run in parallel with M4/M5) |
| **M7** | Hardening & Release v0.1 | Device safety, `--polite`, documentation, packaging | Working `pipx install`, complete README, `v0.1.0` tag | M5, M6 |

```text
M0 ─► M1 ─► M2 ─► M3 ─┬─► M4 ─► M5 ─┐
                      └─► M6 ───────┴─► M7
```

---

## 3. Milestone Details

### M0 — Decision foundations *(current phase)*
- Answer the questions in [03-open-decisions.md](03-open-decisions.md) and turn the answers into ADRs.
- Run the spikes in [05-spikes.md](05-spikes.md) (manual `adb` experiments, no product code).
- Define the **test target app** (see §4): without it no milestone is verifiable.
- Choose the license and write the final disclaimer.
- **Exit:** every *blocking* decision has an ADR in `Accepted` status.

### M1 — Skeleton & minimal Domain
- `pyproject.toml` (uv), ruff, pytest, pre-commit, CI (GitHub Actions or equivalent).
- Domain: `UINode`, `AppMetadata`, `CrashEvent`, `ActionCommand` (+ subtypes), `SessionContext`, domain events.
- Minimal ports: `DeviceDriver`, `CrashSentinel`, `StaticAnalyzer` (the others arrive with the slices that use them).
- Asynchronous event bus with tests.
- **Exit:** domain unit tests ≥ 90% coverage; no external imports in the `domain` package (enforced by test/lint).

### M2 — Device reconnaissance
- `AndroidDriver` (adbutils): device enumeration, physical vs emulator, root info, SDK version.
- `bombarda list`: devices + third-party apps.
- `bombarda doctor`: checks for `adb`, `aapt2`, `retrace`, Java, udev permissions, LLM endpoint (stub until M5).
- Interactive selection when no target is given.
- Install from `--apk` (including `.apks`, see decision D-04) and app launch.
- **Exit:** manual tests documented on 1 physical device + 1 emulator.

### M3 — Blind end-to-end
- `static_mapper`: exported components, intent filters, deep links, stack detection (Flutter/RN/Compose/WebView).
- `sentinel`: logcat stream → `CrashEvent` (FATAL EXCEPTION, ANR, native crash), basic deduplication.
- `intent_fuzzer`: deterministic generation with `--seed`.
- Command ring buffer.
- `BlindStrategy` + reduced FSM (`BOOTSTRAP → STRESSING → RECOVERING → TEARDOWN`).
- Rich summary at end of run.
- **Exit:** the target app crashes in at least N known ways via Intent and all of them are detected and deduplicated.

### M4 — Deterministic UI chaos
- `ui_adapter` (uiautomator2) → `UINode`.
- `tree_pruner` per stack (Views/XML, Compose; Flutter/WebView best-effort).
- Structural `state_hasher`.
- `concurrency_hammer`, `lifecycle_thrasher` (rotations, permission revocation, network, background).
- `NavigationGraph` populated by hash-guided random exploration (no LLM).
- **Exit:** race-condition/lifecycle crashes of the target app detected; token reduction measured on UI trees.

### M5 — AI navigation
- `NavigatorPort` + LiteLLM adapter with structured output (validation at the adapter boundary).
- `skill_loader` + the 4 skills.
- `INFILTRATING` / `EXPLORING` states, `LightStrategy`, `MaximaStrategy`.
- Test credential handling from config.
- Token budget / estimated cost at end of run.
- **Exit:** with a local model (Ollama) and a cloud one, the `light` profile gets past the target app's onboarding + login.

### M6 — Forensics & Report
- Pipeline: `Deduplication → RetraceDeobfuscation → SourceCodeMapper → SeverityClassifier`.
- `--mapping`, `--source`, `--save`, `--out`, `--ci` (exit code).
- Jinja2 HTML/Markdown templates with screenshots, logs, reproduction commands.
- **Exit:** a crash of the R8-obfuscated target app is shown with source file/line.

### M7 — Hardening & Release
- App pinning, battery temperature monitoring, system package blocklist.
- `--polite` (implementation depends on spike S-06).
- `--wipe`, `--no-pin`.
- README, contributor guide, examples, `pipx` packaging.
- **Exit:** `v0.1.0` tag.

---

## 4. Test target app ("The Dummy")

We need an Android app **that we own**, deliberately fragile, containing known and catalogued crashes. It is the test bench for every milestone and the fixture for end-to-end tests. Proposed minimum content:

- Exported Activity that crashes on a missing / wrongly typed extra (NPE, ClassCastException).
- Deep link with fragile URI parsing.
- Login screen (fixed test credentials) guarding the deep screens.
- Form with date/amount fields that crash on malformed input (NumberFormatException).
- Button with a race condition (double tap → double transaction / IllegalStateException).
- Fragment that crashes on rotation during an asynchronous operation.
- Screen that crashes when a runtime permission is revoked.
- One Compose screen, one WebView, (optional) one Flutter screen.
- An R8-obfuscated build with `mapping.txt` to test retrace.
- A native (JNI) crash and a triggerable ANR.

Open decision: where it lives (`fixtures/` subfolder of this repo or a separate repo) → see D-12.

---

## 5. Definition of Done (for every task)

- Respects the Dependency Rule (no outward imports from `domain`).
- Unit tests for pure logic; tests with fakes/mocks of the ports for the application layer.
- `ruff` clean, type-annotated.
- Behavior documented (CLI help or docs) when visible to the user.
- Manually verified on the target app when it touches the device.
- Delivered through a Pull Request made of small, self-contained, easy-to-review commits. Large milestones are split into several PRs, each a coherent reviewable step.

---

## 6. Out of scope for v0.1

- iOS (only the port design must make it possible; **no placeholder files**, see D-11).
- Phase 2 (vulnerability discovery).
- Parallel execution on multiple devices (ports and `SessionContext` must allow it, but the command is not in v0.1 — see D-09).
- Graphical interface.
