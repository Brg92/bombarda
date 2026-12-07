# Project Blueprint: Bombarda

> **Master Context Document** — This file gathers the vision, requirements, Clean Architecture, Design Patterns, Skills and Scripts system, full CLI interface (profiles, flags, subcommands), technology stack, repository structure and legal/operational constraints of **Bombarda**. It is meant to be stored in the repository and used as a complete reference in new work sessions.

---

## 1. Project Vision and Goal

* **Project Name:** **Bombarda** (CLI: `bombarda`)
* **Nature of the project:** Open Source tool for Linux (developed and tested natively on Pop!\_OS).
* **Problem to solve:** With the spread of LLMs, many apps are published that were developed without architectural supervision ("vibe-coded"). These apps often work on the main path (*happy path*), but collapse as soon as they are subjected to real conditions, unexpected input or stress.
* **Primary Goal (Phase 1 - Crash Hunting):** Build a **hybrid adversarial engine (AI + Deterministic Chaos)** able to target a mobile app, get past the initial barriers (onboarding/authentication) and actively bombard it for prolonged sessions (up to 30+ minutes) with the explicit goal of **making it crash in every possible way**, isolating each error in a reproducible report.
* **Future Evolution (Phase 2 - Vulnerability Discovery & iOS):**
  1. Extend the engine's sensors to turn detected crashes and anomalies into security findings (e.g. *Intent/URL Scheme Spoofing*, *XSS/SQLi*, token leakage in logs, path traversal).
  2. Add the **iOS** driver without rewriting the core engine, thanks to a plugin architecture based on abstract interfaces.

---

## 2. Functional and Operational Requirements

### A. Target Input Modes
The tool supports three uniform launch modes:
1. **Local Package File (`bombarda -a path/to/app.apk` or `.ipa` in the future):** Installs the package on the target and starts the analysis.
2. **Already installed app (`bombarda -p com.example.app`):** Points directly to an app already present on the device/emulator. Temporarily extracts the package/metadata from the device for static analysis and leverages any login sessions already authenticated by the user.
3. **Interactive selection (`bombarda` without target):** Lists the third-party apps installed on the connected device, letting the user pick one on the fly.

* **Optional White-Box Enrichment (`--source` / `--mapping`):** If the user provides the source code or deobfuscation symbols (R8/ProGuard `mapping.txt` on Android, `.dSYM` on iOS), Bombarda deobfuscates stacktraces and links crashes to the exact lines of code.

### B. Target Hardware and Environment
* **Host OS:** Linux (native, zero blocking dependencies on macOS for the MVP).
* **Target Execution:**
  * **Physical Devices (USB / Wi-Fi):** Automatic detection when connected. Tactics adapted to non-root/non-jailbroken environments (e.g. automatic re-login instead of system snapshots, app pinning to avoid leaving the target app, thermal/battery monitoring).
  * **Emulators / Simulators:** Automatic start of the Android emulator (Headless / KVM) if no physical device is present; use of post-login snapshots for instant restore after crashes.
  * **Multi-device:** Ability to specify the device ID (`--device`) or run parallel tests on multiple devices.

### C. LLM Agnosticism
* The user can configure **any LLM model** (Cloud via API key such as OpenAI, Anthropic, Gemini, OpenRouter, or Local Models on Linux via **Ollama** / **vLLM**).

---

## 3. CLI Specification: Profiles, Flags and Subcommands

### A. Intensity Profiles (Mutually Exclusive)

| Profile / Flag | Behavior | Ideal use case |
| :--- | :--- | :--- |
| **Default (`light`)** | Lasts **3–5 minutes**. The LLM explores only the main screens and the deterministic engine applies basic malformed input and rotations, avoiding destructive stress on the system. | Quick check ("smoke test") right after receiving an APK or before opening a Pull Request. |
| **`--maxima` (`-m`)** | Lasts **30 minutes** (or until exhaustion). Activates all modules at once: deep post-login exploration, `Intent` bombardment, network cuts, permission revocation and killing of background processes. | Full stability audit before a release or to take apart unstable apps. |
| **`--blind` (`-b`)** | **Zero LLM calls**. Skips intelligent navigation and immediately launches deterministic chaos and `Intent` fuzzing at the highest possible speed. | Offline zero-cost testing, or when you only want to check whether the components exposed in the Manifest withstand corrupted input. |

### B. Full Flag Table

#### 1. Target and Device
| Flag | Short | Description | Default |
| :--- | :--- | :--- | :--- |
| `--apk <path>` | `-a` | Path of a local `.apk` (or `.apks`) file to install and test. | `None` |
| `--package <id>` | `-p` | Package name of an app already installed on the device (e.g. `com.example.app`). | Interactive selection if omitted |
| `--device <serial>` | `-d` | ID of the target device or emulator (useful if more than one is connected). | Auto-detection (first available device) |
| `--platform <name>` | — | Target platform (`android` now, prepared for `ios`). | `android` |

#### 2. Intensity and Duration
| Flag | Short | Description | Default |
| :--- | :--- | :--- | :--- |
| `--maxima` | `-m` | Activates the full assault (30 min, all chaos vectors and Intent fuzzing). | `False` (`light` mode) |
| `--blind` | `-b` | Disables the LLM: launches only deterministic chaos and Intent fuzzing. | `False` |
| `--duration <min>` | `-t` | Overrides the default duration of the chosen profile (e.g. `-t 10` for 10 minutes). | `3` (light) / `30` (maxima) |
| `--seed <int>` | — | Fixes the random generator seed to repeat exactly the same barrage. | Random (printed at end of run) |

#### 3. Artificial Intelligence and Context
| Flag | Short | Description | Default |
| :--- | :--- | :--- | :--- |
| `--model <name>` | — | LLM model in LiteLLM format (e.g. `ollama/qwen2.5`, `gemini/gemini-2.5-flash`). | From config file / env |
| `--api-base <url>` | — | Custom endpoint (e.g. `http://localhost:11434` for Ollama or a vLLM server). | Provider default |
| `--config <path>` | `-c` | YAML/TOML file with login credentials, custom payloads or UI exclusions. | `~/.config/bombarda/config.toml` |
| `--mapping <path>` | — | `mapping.txt` (R8/ProGuard) or `.dSYM` file to deobfuscate stacktraces in real time. | `None` |
| `--source <dir>` | — | Source code folder used to link crashes to lines of code in the report. | `None` |

#### 4. Operational Behavior and Safety
| Flag | Short | Description | Default |
| :--- | :--- | :--- | :--- |
| `--save` | `-s` | Saves the detailed report, screenshots and forensic logs to disk. | `False` (on-screen summary only) |
| `--out <dir>` | `-o` | Destination folder for files saved with `--save`. | `./bombarda-reports/<timestamp>` |
| `--polite` | — | Enables rate-limiting on outgoing network traffic to avoid stressing real backends. | `False` |
| `--wipe` | — | Clears app data (`pm clear`) after every severe crash to restart clean. | `False` (protects sessions on physical device) |
| `--no-pin` | — | Disables screen locking on the app (App Pinning), useful for testing external deep links. | `False` (App Pinning active on physical devices) |
| `--ci` | — | Disables Rich animations and returns exit code `1` if at least one crash/ANR is detected. | `False` |

### C. Service Subcommands
* **`bombarda run` (or simply `bombarda`):** Main command that starts the analysis/attack according to the specified flags.
* **`bombarda doctor`:** Checks that `adb`, `aapt2`, `retrace`, USB permissions (`udev`) and the configured LLM endpoint respond correctly.
* **`bombarda list`:** Shows the connected devices and the filtered list of installed third-party apps with their package name ready to copy.

### D. Usage Examples
```bash
# Quick check (Light) on an app already installed on a USB phone, without saving to disk
bombarda -p com.example.app

# Full assault (Maxima) on a local APK with a local LLM (Ollama) and evidence saving
bombarda -a ./app-release.apk -m -s --model ollama/llama3.1

# Safe test on an app connected to a production server
bombarda -p com.example.app -m --polite -s

# High-speed blind fuzzing in a CI pipeline with deobfuscation
bombarda -a ./app.apk --blind --mapping ./mapping.txt --ci -s
```

---

## 4. Clean Architecture, Design Patterns and Multi-Platform

The architecture combines **Clean Architecture** and **Hexagonal Architecture (Ports & Adapters)**, respecting the *Dependency Rule* (dependencies point exclusively inward), isolating the domain both from external libraries and from the target operating system (Android today, iOS tomorrow).

```text
                       ┌──────────────────────────────────────┐
                       │  CLI / Presentation (Typer / Rich)   │
                       └──────────────────┬───────────────────┘
                                          ▼
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                        APPLICATION LAYER (Use Cases & FSM)                          │
│                                                                                     │
│  [RunAuditUseCase] ──► [StateMachine Orchestrator] ──► [SkillLoader & Navigator]    │
│         │                          │                               │                │
│         ▼                          ▼                               ▼                │
│  [ForensicPipeline] ◄──── [Async Event Bus] ◄──────── [Chaos Strategy Runner]       │
└─────────┬──────────────────────────┬───────────────────────────────┬────────────────┘
          │                          │                               │
          ▼                          ▼                               ▼
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                     DOMAIN LAYER (Entities, Value Objects, Ports)                   │
│                                                                                     │
│  Entities: CrashEvent, UINode, AppMetadata, NavigationGraph, ActionCommand          │
│  Ports (ABC): StaticAnalyzer, DeviceDriver, UIAdapter, CrashSentinel, PlatformFactory│
└─────────┬──────────────────┬──────────────────┬──────────────────┬──────────────────┘
          │                  │                  │                  │
  ════════╪══════════════════╪══════════════════╪══════════════════╪══════════  (Adapters)
          ▼                  ▼                  ▼                  ▼
  [Android: APK/aapt2] [Android: adbutils] [Android: uiautomator2] [Android: logcat]
  [iOS (future): IPA]  [iOS: pymobiledev3] [iOS: WebDriverAgent]   [iOS: syslog/.ips]
```

### A. Layering (4 Concentric Circles)
1. **Domain Layer (Pure Core):** Contains immutable entities, *Value Objects*, stacktrace deduplication rules and abstract interfaces (*Ports*). Zero imports of external libraries (`adb`, `LiteLLM`, `Typer`, I/O).
2. **Application Layer (Use Cases):** Coordinates the flows (`RunAuditUseCase`, `InspectDeviceUseCase`, `DoctorCheckUseCase`), manages the session state machine and loads the contextual *Skills* for the LLM.
3. **Interface Adapters Layer:** Converts native UI hierarchies into the intermediate `UINode` format, parses system logs into `CrashEvent`, formats output for the terminal dashboard and the reports.
4. **Infrastructure / Frameworks Layer:** Concrete implementations (`adbutils`, `uiautomator2`, `androguard`, `LiteLLM`, `Typer`, `Jinja2`, and in the future `pymobiledevice3` + `WDA` for iOS).

### B. Integrated Design Patterns
* **Abstract Factory (`PlatformFactory`):** Consistently instantiates the family of adapters for the detected target (`AndroidPlatformFactory` now, `IOSPlatformFactory` in the future).
* **Strategy Pattern:**
  * *Intensity profiles:* `LightStrategy`, `MaximaStrategy`, `BlindStrategy`.
  * *Attack vectors:* Each chaos technique (`InputFuzzingStrategy`, `IntentBombardmentStrategy`, `NetworkThrashingStrategy`, `LifecycleChaosStrategy`) is an interchangeable plugin.
* **State Pattern / Finite State Machine:** The orchestrator explicitly transitions through the states `BOOTSTRAP` → `INFILTRATING` → `EXPLORING` → `STRESSING` → `RECOVERING` → `TEARDOWN`.
* **Command Pattern + Lightweight Event Sourcing:** Every action on the device (`TapCommand`, `InjectTextCommand`, `SendIntentCommand`, etc.) is encapsulated in a serializable command. A *ring buffer* records the last $N$ executed commands to guarantee **exact reproducibility** of each crash in the report.
* **Observer / Async Event Bus:** `CrashSentinel` publishes crash events on an asynchronous bus (`asyncio`) to which the state machine, the `ForensicCollector` and the terminal UI react in parallel.
* **Chain of Responsibility (Forensic Pipeline):** Each crash goes through a modular processing chain: `DeduplicationHandler` → `RetraceDeobfuscationHandler` → `SourceCodeMapperHandler` → `SeverityClassifierHandler`.
* **Composition Root & Dependency Injection:** All dependencies are assembled in a single place at CLI startup based on the user's flags.

### C. Explicitly Avoided Anti-Patterns
* **No God Object:** Lean orchestrator that delegates parsing, I/O and AI logic to cohesive collaborators (*Single Responsibility*).
* **No Global Singletons:** State lives in an explicitly injected `SessionContext` object, allowing parallel runs on multiple USB devices without collisions.
* **No Tight Coupling with the LLM:** The AI operates behind a `NavigatorPort` that accepts normalized JSON trees and returns typed commands via `Pydantic`.
* **No Busy-Waiting:** No arbitrary `sleep` loops to catch errors; everything is driven by asynchronous streams and events.
* **No Stringly-Typed Data:** Coordinates, payloads, stacktraces and intents are always modeled as validated *Value Objects*.

---

## 5. Contextual Skills and Deterministic Scripts Architecture

To cut latency, token consumption and exploration loops, Bombarda separates **tactical knowledge for the AI (Skills)** from **high-speed micro-engines (deterministic Scripts)**.

### A. App Mapping Optimizations (Reconnaissance and State Graph)
1. **Pre-Flight Topological Extraction Script (`static_mapper`):** Analyzes the package before launch, extracting exported components, declarative navigation graphs (e.g. *Jetpack Navigation* XML), *Deep Link* schemes and native libraries (detecting Flutter, React Native, Compose, WebView) to build an initial `NavigationGraph`.
2. **Per-UI-Stack Normalization and Pruning Script (`tree_pruner`):** Applies stack-specific cleanup rules (Compose, XML, Flutter, WebView), removing inert layout containers and reducing the UI tree to interactive/informative nodes only (cutting 70–80% of the tokens sent to the LLM).
3. **Structural State Hashing Script (`state_hasher`):** Computes a structural hash of the screen ignoring dynamic text and variable content, letting the system deterministically recognize already visited screens and avoid infinite loops on lists or repetitive tabs.

### B. Attack Phase Optimizations (Playbooks + Micro-Engines)
1. **Contextual Skills for the LLM (Declarative YAML/Markdown Files):**
   Instead of a monolithic prompt, the `SkillLoader` dynamically selects specialized micro-playbooks based on the type of screen detected (reusable on iOS in the future):
   * `auth_onboarding.md`: heuristics to get past login/registration walls, accept policies and inject test credentials.
   * `form_boundary.md`: recognition of critical fields (dates, amounts, searches, uploads) and choice of the most suitable payload generators.
   * `webview_escape.md`: tactics to spot embedded WebViews and test navigations or injections.
   * `navigation_trap.md`: strategies to escape blocking dialogs, system permission prompts or dead ends.
2. **Deterministic Attack Scripts ("The Torpedo" - Zero LLM):**
   Once the LLM has brought the app to an operational screen and classified the targets, pure very-high-frequency scripts take over:
   * `intent_fuzzer`: generates and sends via `adb` systematic combinations of `Intent`s with missing extras, wrong types, corrupted URIs and anomalous flags to all exported components.
   * `concurrency_hammer`: fires bursts of simultaneous taps and fast gestures on submit/transition buttons to trigger *race conditions*.
   * `lifecycle_thrasher`: rapidly alternates screen rotations, runtime permission revocation, network cuts/restores and backgrounding during asynchronous operations.

---

## 6. Technology Stack

* **Language:** Python 3.11+ (`asyncio` for concurrent execution).
* **CLI & Terminal UI:** `Typer` + `Rich`.
* **Configuration & Models:** `Pydantic` + `pydantic-settings` + `PyYAML`.
* **LLM Abstraction:** `LiteLLM`.
* **Android Platform Layer:** `adbutils`, `uiautomator2`, `androguard`, `Pillow`, `lxml` + Android SDK binaries (`adb`, `aapt2`, `retrace`).
* **iOS Platform Layer (Prepared):** `pymobiledevice3`, `facebook-wda`, `plistlib` (stdlib).
* **Network Control (Optional):** `mitmproxy` (latency/error simulation and anti-DoS rate-limiting with `--polite`).
* **Reporting & Packaging:** `Jinja2`, `uv` / `pipx`, `pytest`, `ruff`.

---

## 7. Repository Structure

```text
bombarda/
├── pyproject.toml                  # Dependencies, CLI script (`bombarda`) and ruff/pytest config
├── README.md                       # Quick guide and legal/ethical disclaimer
├── config.example.yaml             # Example LLM configuration, credentials and network limits
├── src/
│   └── bombarda/                   # Main package
│       ├── __init__.py
│       ├── cli.py                  # Typer entrypoint (`run`, `doctor`, `list`) + Composition Root
│       ├── config.py               # Configuration loading and validation (Pydantic)
│       │
│       ├── domain/                 # DOMAIN LAYER: zero external dependencies
│       │   ├── models.py           # Entities & Value Objects (CrashEvent, UINode, ActionCommand, etc.)
│       │   ├── ports.py            # ABC contracts (DeviceDriver, UIAdapter, StaticAnalyzer, CrashSentinel)
│       │   ├── graph.py            # NavigationGraph topological model & deduplication rules
│       │   └── events.py           # Domain events (CrashDetected, StateChanged, SessionTimeout)
│       │
│       ├── application/            # APPLICATION LAYER: Use Cases, FSM & Skill Loader
│       │   ├── use_cases.py        # RunAuditUseCase, InspectDeviceUseCase, DoctorCheckUseCase
│       │   ├── orchestrator.py     # Finite State Machine (BOOTSTRAP -> STRESSING -> RECOVERING)
│       │   ├── event_bus.py        # Async Event Bus (Observer Pattern)
│       │   ├── navigator.py        # AI coordinator that loads Skills and produces ActionCommand
│       │   ├── skill_loader.py     # Dynamic selector of YAML/Markdown playbooks
│       │   └── forensic_pipeline.py# Chain of Responsibility (Dedup -> Retrace -> Source Map)
│       │
│       ├── skills/                 # Declarative playbooks for the LLM (OS-Agnostic)
│       │   ├── auth_onboarding.md
│       │   ├── form_boundary.md
│       │   ├── webview_escape.md
│       │   └── navigation_trap.md
│       │
│       ├── infrastructure/         # INFRASTRUCTURE & ADAPTERS LAYER
│       │   ├── llm/
│       │   │   └── litellm_adapter.py
│       │   ├── reporting/
│       │   │   ├── terminal_presenter.py # Rich dashboard
│       │   │   └── file_reporter.py      # HTML/Markdown generator (--save)
│       │   └── platforms/
│       │       ├── android/
│       │       │   ├── factory.py        # AndroidPlatformFactory
│       │       │   ├── driver.py         # adbutils (USB/Wi-Fi/Emulator + pinning)
│       │       │   ├── ui_adapter.py     # uiautomator2 + tree_pruner + state_hasher
│       │       │   ├── static_mapper.py  # androguard / aapt2 + graph/deep link extraction
│       │       │   ├── sentinel.py       # logcat / ANR / tombstones + retrace
│       │       │   └── scripts/          # Android deterministic micro-engines
│       │       │       ├── intent_fuzzer.py
│       │       │       ├── concurrency_hammer.py
│       │       │       └── lifecycle_thrasher.py
│       │       │
│       │       └── ios/                  # Structural placeholder for future extension
│       │           ├── factory.py        # (Future) IOSPlatformFactory
│       │           ├── driver.py         # (Future) pymobiledevice3
│       │           ├── ui_adapter.py     # (Future) WebDriverAgent -> UINode JSON
│       │           ├── static_mapper.py  # (Future) IPA / Info.plist analysis
│       │           └── sentinel.py       # (Future) syslog + .ips file parser
│       │
│       └── templates/              # Jinja2 templates for reporting (--save)
│           ├── report.html.j2
│           └── report.md.j2
│
└── tests/                          # Unit tests and interface mocks
    ├── domain/
    ├── application/
    └── infrastructure/
```

---

## 8. Built-in Legal, Ethical and Safety Constraints

* **License and Disclaimer:** *Dual-use* tool, legal for QA and security testing. The `README.md` must include from the very first commit an explicit disclaimer that authorizes its use only on one's own apps or apps for which explicit authorization is held.
* **Anti-DoS Protection toward Third-Party Backends (`--polite`):** Built-in rate-limiting / network filtering mechanism to prevent `--maxima` sessions from generating anomalous traffic or outages toward third-party API servers.
* **Hardware Safety (Physical Devices):** *App Pinning* enabled by default (can be disabled with `--no-pin`), blocking of critical system packages and battery temperature monitoring with automatic pause in case of overheating.

---

## 9. MVP v0.1 Roadmap (Next Steps)

1. Initialize the `bombarda` repository with `pyproject.toml`, the **Domain Layer** (`models.py`, `ports.py`, `graph.py`, `events.py`) and the asynchronous Event Bus.
2. Implement `cli.py` (Composition Root) with the profiles (`light`, `--maxima`, `--blind`), all flags and the `doctor` and `list` subcommands.
3. Implement `AndroidPlatformFactory` with `driver.py`, `sentinel.py` and `static_mapper.py` (physical device/emulator detection, app launch from APK or package, crash capture and static map).
4. Implement `ui_adapter.py` (with `tree_pruner` and `state_hasher`) and the first deterministic scripts (`intent_fuzzer`, `concurrency_hammer`, `lifecycle_thrasher`).
5. Implement `navigator.py`, `skill_loader.py` (with the first 4 Markdown Skills) and the `LiteLLM` adapter.
6. Wire `orchestrator.py` (FSM) and `file_reporter.py` (forensic Chain of Responsibility) to run end-to-end sessions with a terminal summary by default and full saving via `--save`.
