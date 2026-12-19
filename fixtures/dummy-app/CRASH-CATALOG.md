# Dummy app — crash catalog

The test target app (see [ADR-0007](../../docs/adr/0007-test-target-app-in-repository.md)) is an Android app built to crash in known ways. This catalog is its specification and the oracle for end-to-end tests: every entry has a stable ID, and tests assert that Bombarda detects it.

**IDs are permanent.** Never renumber or reuse an ID; retire an entry by marking it *Removed*.

## App requirements

| Item | Value |
|---|---|
| Language | Java on framework APIs for the M3 entries, built by `scripts/build_dummy_app.py` ([ADR-0046](../../docs/adr/0046-dummy-app-build-and-triggers.md)); Kotlin and Gradle to be reconsidered with the first Compose entry (`COMP-01`, M4) |
| `minSdk` / `targetSdk` | 26 / 35 (explicit `android:exported` on every component; `ApplicationExitInfo` available on API 30+ for spike S-03) |
| UI stacks | Views (XML) in M3; Jetpack Compose (M4), WebView and one custom `Canvas` screen (M5) to come |
| Flutter | Not in v0.1 (keeps the Gradle build light); ID `FLT-01` is reserved |
| Login | Fixed test credentials, stored only in the app's test configuration; deep screens are behind login |
| Build variants | `debug` (the committed `dist/dummy.apk`); `release` obfuscated with R8 producing `mapping.txt` comes with `R8-01` (M6) |
| Native code | One JNI library for `NAT-01`, compiled from `src/jni/nat01.c` with the pinned NDK |

Severity values follow [ADR-0015](../../docs/adr/0015-crash-severity-levels.md). Each section title names the milestone whose exit criterion depends on detecting its entries.

## Crashes

### Intent and deep link surface (M3)

| ID | Where | Trigger | Expected | Severity | Found by |
|---|---|---|---|---|---|
| INT-01 | Exported Activity | Missing String extra | `NullPointerException` | MEDIUM | `intent_fuzzer` |
| INT-02 | Exported Activity | Extra of the wrong type | `ClassCastException` | MEDIUM | `intent_fuzzer` |
| INT-03 | Exported Activity | Malformed Parcelable extra | *Removed (cannot be triggered from adb)* | — | — |
| INT-04 | Exported Service | Missing action, with the app in the foreground; a null Intent cannot be sent from adb ([ADR-0046](../../docs/adr/0046-dummy-app-build-and-triggers.md)) | `NullPointerException` | MEDIUM | `intent_fuzzer` |
| INT-05 | Exported Activity | Malformed data URI sent with `-d` | Exception defined by the app | MEDIUM | `intent_fuzzer` |
| DL-01 | Deep link `dummy://item/{id}` | Non-numeric `id` | `NumberFormatException` | MEDIUM | `intent_fuzzer` |
| DL-02 | Deep link | Missing path segment | `IndexOutOfBoundsException` | MEDIUM | `intent_fuzzer` |

### Process-level signals (M3)

| ID | Where | Trigger | Expected | Severity | Found by |
|---|---|---|---|---|---|
| ANR-01 | Button | Blocks the main thread for 10 s | ANR | MEDIUM | `sentinel` |
| NAT-01 | Button (JNI) | Native null dereference | `SIGSEGV`, tombstone | CRITICAL | `sentinel` (`crash` log buffer and system record, S-03) |
| LOW-01 | App start | Exception caught and logged | Non-fatal logged exception | LOW | `sentinel` |
| LOW-02 | App start | Disk read on the main thread | StrictMode violation | LOW | `sentinel` |
| FLOOD-01 | Button | Starts at least four threads that write log lines without pause, then throws an uncaught exception on the main thread | Java exception whose report may never reach the log stream, while the system still registers the crash (S-01) | HIGH | `sentinel`, system records (`events`); tests that the crash is counted once even without a stack |

### Deterministic UI chaos (M4)

| ID | Where | Trigger | Expected | Severity | Found by |
|---|---|---|---|---|---|
| FORM-01 | Amount form | `abc`, `1,5`, empty string | `NumberFormatException` | HIGH | UI chaos |
| FORM-02 | Date form | Malformed date | `DateTimeParseException` | HIGH | UI chaos |
| FORM-03 | Search field | 10,000 characters hitting a catastrophic regex | ANR | MEDIUM | UI chaos |
| RACE-01 | "Pay" button | Double tap | `IllegalStateException` | HIGH | `concurrency_hammer` |
| RACE-02 | Navigation | Rapid back + tap | `IllegalArgumentException` (unknown destination) | HIGH | `concurrency_hammer` |
| WIN-01 | Screen with a delayed action | Tap an async action, then Back before it completes | `WindowManager$BadTokenException` (dialog on a finished Activity) | HIGH | `concurrency_hammer` |
| LIFE-01 | Fragment | Rotation during an async operation | `IllegalStateException` (fragment not attached) | HIGH | `lifecycle_thrasher` |
| LIFE-02 | Stateful screen | Background, process kill, resume | `NullPointerException` on lost state | HIGH | `lifecycle_thrasher` |
| PERM-01 | Location screen | Runtime permission revoked | `SecurityException` | HIGH | `lifecycle_thrasher` |
| NET-01 | List loading | Network cut during fetch | Unhandled `UnknownHostException` | HIGH | `lifecycle_thrasher` |
| SER-01 | List / detail | Network cut makes the screen load a bundled cached JSON with `null` in a non-nullable field | `NullPointerException` / `JsonDataException` during deserialization | HIGH | `lifecycle_thrasher` |
| COMP-01 | Compose list | Fast filter and scroll | `IndexOutOfBoundsException` | HIGH | UI chaos on Compose |

### LLM navigation (M5)

| ID | Where | Trigger | Expected | Severity | Found by |
|---|---|---|---|---|---|
| AUTH-01 | Profile, behind login | Save with an empty field | `NullPointerException` | HIGH | LLM navigation |
| WEB-01 | WebView with JS bridge | Malformed input to a `@JavascriptInterface` method that rethrows on the main thread | Exception in the bridge | HIGH | WebView skill |
| OPQ-01 | Custom `Canvas` screen (signature pad) | Tap in a specific region of the canvas | `IllegalArgumentException` | HIGH | Screenshot fallback ([ADR-0016](../../docs/adr/0016-llm-input-text-first.md)); may also be hit by random taps in M4 |
| BOOT-01 | Deep settings screen | Saving a setting makes every launch crash | Crash loop | CRITICAL | LLM navigation + `RECOVERING` |

### Forensics (M6)

| ID | Where | Trigger | Expected | Severity | Found by |
|---|---|---|---|---|---|
| R8-01 | `release` build | Same trigger as INT-01 | Obfuscated stack trace, deobfuscated to source file and line | MEDIUM | retrace with `--mapping` |

## Precision controls

Screens that look like the crash sites above but are written defensively. They **must not** appear in a report; any finding on them is a false positive.

| ID | Mirrors | Defensive behavior |
|---|---|---|
| CTRL-01 | INT-01, INT-02 | Exported Activity that validates extras and shows an error |
| CTRL-02 | FORM-01, FORM-02 | Form that validates input and shows field errors |
| CTRL-03 | RACE-01 | Button disabled while its action runs |
| CTRL-04 | LIFE-01, LIFE-02 | Screen using `ViewModel` and `SavedStateHandle` |

## End-to-end test notes

- Each test starts from a clean app state (`adb shell pm clear` on the dummy package). `LOW-01` and `LOW-02` still fire at every start of the process, whichever component starts it, so every run and every crash sample holds them once per process start.
- `BOOT-01` corrupts persisted state on purpose: run it last, or always follow it with `pm clear`, so it cannot contaminate other scenarios.
- `NAT-01` depends on the crash data sources confirmed by spike S-03 on non-root devices.
- `FLOOD-01` checks the second crash signal of spike S-01: the test passes when the crash is detected exactly once, whether or not its stack trace was read from the log stream. On Android 16 and 10 emulators 6 of 20 and 16 of 20 such crashes had no stack trace in the stream, so the test must not require one. Run it with the flood threads in the same process as the crash.
- The exit criteria of M3–M6 refer to the IDs in this catalog.
