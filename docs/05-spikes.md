# Technical Spikes

> Short, time-boxed experiments to reduce uncertainty **before** writing product code.
> They are run with manual `adb` commands or throwaway scripts outside the repo. Record the outcome below.

Spikes assigned to **M0** can change the architecture and must be completed to close Milestone 0. The others run at the start of the milestone that needs them.

**Golden samples and personal data.** Samples committed as golden test data ([ADR-0019](adr/0019-testing-strategy.md)) must contain no personal data:
- UI dumps and screenshots come only from sample projects with fake data, never from apps signed in to a real account;
- logcat streams keep only the target app's process and the system lines that report its crashes (ANR report, native crash dump), and every sample is reviewed by hand before the commit;
- prefer an emulator or a device without personal accounts for all spikes that record samples.

| ID | Question | Timebox | Milestone | Outcome |
|---|---|---|---|---|
| S-01 | Reliable asynchronous logcat stream? | 0.5 d | M0 | — |
| S-02 | Extracting and reinstalling split APKs | 0.5 d | M2 | — |
| S-03 | Crash detection on **non-root** devices | 1 d | M0 | — |
| S-04 | App pinning via adb without user interaction | 0.5 d | M7 | — |
| S-05 | Cutting the network without losing the adb connection | 0.5 d | M4 | — |
| S-06 | Feasibility of `--polite` (rate-limiting) | 1 d | M0 | — |
| S-07 | UI tree quality: Views, Compose, Flutter, WebView | 1 d | M0 | — |
| S-08 | Post-login emulator snapshots | 0.5 d | M5 | — |
| S-09 | Local LLM: can a small model navigate? | 1 d | M0 | — |
| S-10 | R8 retrace from CLI and Java prerequisites | 0.5 d | M2 | — |

---

### S-01 — Asynchronous logcat
- `adb logcat -v threadtime -b crash,main,system` read as a stream: lines lost under load? Behavior on USB disconnection?
- Does filtering by the target app's PID survive process restarts (`--pid` changes)?
- **Success criterion:** no crash lost across 50 consecutive provoked crashes.
- **Samples:** save the raw logcat streams as golden test data (Android version, device type).

**Outcome** (2026-12-08, x86_64 emulators, Android 16 and Android 10)

**Success criterion met:** no crash was lost across 50 consecutive Java crashes, with a process restart between each, on both versions. A separate stress test shows that logcat alone does lose crashes when the app floods the log (see "Under load").

Environment (emulator 37.3.10, adb 37.0.3, headless, port 5554):

| | Android 16 | Android 10 |
|---|---|---|
| Emulator image | `Medium_Phone_API_36.1`, Google Play, booted `-read-only` | API 29 `google_apis`, wiped data |
| `ro.build.version.release` | 16 | 10 |
| `ro.build.type` | `user` | `userdebug` |
| `ro.build.fingerprint` | `google/sdk_gphone64_x86_64/emu64xa:16/BE4B.251210.005/14574095:user/release-keys` | `google/sdk_gphone_x86_64/generic_x86_64:10/QSR1.211112.011/13135432:userdebug/dev-keys` |
| `adb root` | refused | works |

**Method.** A throwaway app (debug build, no R8) provoked each fault on request. A throwaway Python script read `adb logcat -v threadtime -b crash,main,system` through `asyncio.create_subprocess_exec`, with an unfiltered, a `--pid` and a `--uid` stream side by side, all as the non-root shell. A separate `events` stream recorded what the system itself registered (`am_crash`, `am_anr`). Each Java crash carried a sequence number, and faults were paced by fixed pauses, independent of the stream under test.

| Fault | Provoked | Registered by the system | Unfiltered, 16 | Unfiltered, 10 | `--pid`, 16 and 10 | `--uid`, 16 |
|---|---|---|---|---|---|---|
| Java crash | 50 | 50 | 50 | 50 | 1 | 50 |
| Native crash | 10 | 10 | 10 | 10 | 0 | 10 |
| ANR | 5 | 5 | 5 | 5 | 0 | 0 |
| Caught exception | 5 | not applicable | 5 | 5 | not measured | not measured |
| StrictMode disk read | 5 runs | not applicable | 15 reports | 15 reports | not measured | not measured |

Time from the launch command to the detected Java crash, app start included: median 0.70 s, maximum 0.91 s on Android 16; 0.44 s and 0.55 s on Android 10.

**Recognition markers.**
- Java crash: tag `AndroidRuntime`, `FATAL EXCEPTION`, then `Process: <package>, PID: <n>`.
- Native crash: tag `DEBUG`, `*** *** ***` header, then `>>> <package> <<<`. The lines are written by the crash dumper, not by the app's process.
- ANR: tag `ActivityManager`, `ANR in <package>`, then `PID:` and `Reason:`. The lines are written by `system_server`. `WindowManager` can log its own `ANR in Window{...}` line for the same hang, which must not be counted twice.
- Caught exception: an error-level throwable line under the app's own tag. The harness knew the tag; a generic recognizer has to attribute by process instead.
- StrictMode: tag `StrictMode`, `StrictMode policy violation`.

**Filtering across restarts.** `--pid` does not survive: it keeps only the instance it was started with. `--uid` follows restarts and includes the native dump, but drops the ANR report, and Android 10's `logcat` does not recognize the option.

**Under load.**
- Android 16, one thread writing numbered lines: 81,939 of 100,000 and 439,771 of 500,000 arrived (12–18% lost). Order was preserved and the main stream carried no marker of the loss; `liblog` drop counters appear in the `events` buffer.
- Crash while four threads of the same process were logging: 14 of 20 Java crashes detected on Android 16 and 4 of 20 on Android 10; native 5 of 5 on both. The `events` stream had all 25 `am_crash` records on both. On Android 16 the missing traces were also absent from `logcat -d -b crash`, so they never reached the log daemon and no reader can recover them.

**Connection drop.** `adb -s <serial> reconnect` does cut the stream: `logcat` exits with status 255 and nothing on stderr. Restarting it with `-T <timestamp of the last line read>` recovered a crash provoked while no reader was attached, and the one after it (both versions).

**Relaunching after a crash.** After repeated crashes the system keeps the dead process behind its error dialog: a plain `am start` is delivered to that activity and no new process starts (seen on Android 16). The harness relaunched with `am start -S`.

**Not verified:** physical USB disconnection, adb over Wi-Fi, device reboot, a gap long enough to overwrite the buffer, physical devices and vendor builds, ANR detection under log flood, `events` read by the same `logcat` process as the other buffers, R8-minified builds, multi-process apps.

**Impact on [ADR-0008](adr/0008-async-core-thread-bridged-adapters.md):** its condition is met; reading logcat as an asynchronous subprocess stream is confirmed.

**Impact on the `CrashSentinel` port:**
- Read without a PID filter and attribute events by package name inside the parser.
- Also consume `am_crash` and `am_anr` from the `events` buffer as a second signal: `system_server` writes them, so an app flooding the log does not suppress them. They carry no stack trace, the PID field of a native `am_crash` is that of `system_server`, and Android 16 appends one more field than Android 10.
- Treat the end of the stream as a normal event: restart from the last timestamp, de-duplicate, and record the gap.
- Whatever relaunches the app after a crash must force-stop it first.

Golden sample candidates, in `~/bombarda-spikes/s01-s03/samples/{android16,android10}/`, to be reviewed and committed in M1: `logcat-stream-50java-10native-5anr.log`, `logcat-events-50java-10native-5anr.log`, `logcat-caught-and-strictmode.log`.

### S-02 — Split APKs
- `pm path <pkg>` on Play Store apps → how many files? Does `adb pull` work without root?
- `adb install-multiple` with the extracted files; handling bundletool `.apks`.

### S-03 — Crashes on non-root
- Tombstones (`/data/tombstones`) are unreadable without root: alternatives → `dumpsys dropbox --print data_app_crash`, `dumpsys activity exit-info <pkg>` (Android 11+), logcat `crash` buffer.
- ANR: `/data/anr/traces.txt` not accessible → `dumpsys dropbox data_app_anr`?
- **Output:** "data source × Android version × root/non-root" matrix.
- **Samples:** save raw tombstones, `dumpsys dropbox` and `exit-info` outputs as golden test data.

### S-04 — App pinning
- Do `am task lock <taskId>` / `cmd activity` work without device-owner? Is on-screen confirmation required?
- Alternative: watchdog that detects leaving the app (`dumpsys activity activities` / focus event) and brings it back to the foreground.

### S-05 — Network
- `svc wifi disable`, `svc data disable`, `cmd connectivity airplane-mode enable` on non-root.
- With adb **over Wi-Fi**, cutting Wi-Fi kills the session: detect the connection type and restrict the available vectors.
- Alternatives without a real cut: proxy that returns errors (depends on S-06).

### S-06 — `--polite`
- `mitmproxy` + global proxy (`settings put global http_proxy`): apps with target SDK ≥ 24 do not trust user CAs → HTTPS inspection impossible on non-root devices.
- Rate-limiting, however, does not require TLS inspection: a TCP/CONNECT proxy limiting connections/sec per host is enough. Feasible?
- **Output:** realistic implementation proposal or downscoping of the requirement (ADR).

### S-07 — UI tree
- The dummy app does not exist yet: use substitute apps outside the repository (installed apps or sample projects with Views, Compose, WebView, a login screen and a custom Canvas screen). Substitutes are throwaway and are not committed.
- `uiautomator2` dump on: Views/XML app, Compose app, Flutter app (with and without semantics), WebView (is content visible?).
- Impact of installing the uiautomator2 agent on a physical device (extra apps installed, to be removed at end of run?).
- Measure raw vs pruned tree size (estimated tokens).
- **Samples:** save the raw hierarchy dumps per UI stack as golden test data.

### S-08 — Emulator snapshots
- `adb emu avd snapshot save/load <name>`: restore times, headless compatibility (`-no-window`), KVM on Pop!_OS.

### S-09 — Local LLM
- The dummy app does not exist yet: use substitute apps outside the repository (installed apps or sample projects with Views, Compose, WebView, a login screen and a custom Canvas screen). Substitutes are throwaway and are not committed.
- With Ollama (e.g. qwen2.5 7B / llama3.1 8B) and a pruned tree of the target app: does the model produce valid JSON commands and get past the login?
- Latency per step and malformed output rate. Comparison with a cheap cloud model.
- Also try a local vision-capable model on the opaque Canvas screen (crash OPQ-01) to validate the screenshot fallback of ADR-0016 without a cloud provider.

### S-10 — Retrace
- Availability of `retrace` in cmdline-tools / R8, required Java version, input/output format, time per stacktrace.
