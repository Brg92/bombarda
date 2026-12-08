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

**Outcome** (2026-12-08, x86_64 emulators, Android 16 and Android 10; builds listed under S-01)

**Java crashes, native crashes and ANRs can all be detected and described without root on both versions.** No single source is complete.

**Method.** On a fresh boot of each emulator: one Java crash, one native crash and two broadcast ANRs (in one the process survived and was then force-stopped; in the other `hide_error_dialogs=1` let the system kill it). Every source was read as the shell user, then with `adb root` on Android 10.

✓ readable and reports the fault · ✗ denied or not available · — records nothing for this fault · n/v not verified

| Fault | Source | Content | 10 shell | 10 root | 16 shell | 16 root |
|---|---|---|---|---|---|---|
| Java | `logcat -b crash` | full stack trace, PID, package | ✓ | ✓ | ✓ | n/v |
| Java | `logcat -b events`, `am_crash` | PID, package, class, message, file and line; no stack | ✓ | ✓¹ | ✓ | n/v |
| Java | `dumpsys dropbox`, `data_app_crash` | process headers and full stack | ✓ | ✓ | ✓² | n/v |
| Java | `dumpsys activity exit-info` | reason 4, PID, time; no stack | ✗ | ✗ | ✓ | n/v |
| Native | `logcat -b crash` | `Fatal signal` line and dump of the crashing thread | ✓ | ✓ | ✓ | n/v |
| Native | `logcat -b events`, `am_crash` | `Native crash` and signal name | ✓ | ✓¹ | ✓ | n/v |
| Native | dropbox `data_app_native_crash` | process headers and dump of the crashing thread | ✓ | ✓ | ✓² | n/v |
| Native | dropbox `SYSTEM_TOMBSTONE` | tombstone text, cut with `[[TRUNCATED]]` | ✓ | ✓ | ✓² | n/v |
| Native | `dumpsys activity exit-info` | reason 5, signal number; no trace | ✗ | ✗ | ✓ | n/v |
| Native | `/data/tombstones` | complete tombstone | ✗ | ✓ | ✓ | n/v |
| ANR | `logcat -b crash` | nothing | — | — | — | n/v |
| ANR | `logcat -b main,system`, `ANR in` | PID, reason, load, CPU usage; no stack | ✓ | ✓¹ | ✓ | n/v |
| ANR | `logcat -b events`, `am_anr` | PID, package, reason | ✓ | ✓¹ | ✓ | n/v |
| ANR | dropbox `data_app_anr` | headers, CPU usage, thread stacks | ✓ | ✓ | ✓² | n/v |
| ANR | `dumpsys activity exit-info` | reason 6, only in the conditions below | ✗ | ✗ | ✓ | n/v |
| ANR | `/data/anr` | complete traces; the shell can list but not read them | ✗ | ✓ | ✗ | n/v |
| Native, ANR | `adb bugreport` | zip with the `/data/tombstones` and `/data/anr` files | ✓ | n/v | ✓ | n/v |

¹ Not read again as root; marked from the shell result. ² Rate-limited, see below.

**Limits found.**
- **Tombstones are readable by the shell on the Android 16 emulator** (`-rw-rw-r--`, `adb pull` works), contrary to the premise of this spike. On Android 10 they are not. Physical devices and vendor builds were not checked.
- **Dropbox rate limit (Android 16 only).** Only 6 entries per tag were accepted in a burst: the 50 Java crashes of the S-01 run added none, and the next accepted entry reported `Dropped-Count: 50`. Android 10 kept all of them (74 `data_app_crash` entries).
- **Dropbox truncation.** `SYSTEM_TOMBSTONE` printed about 99 KB of a 490 KB tombstone on Android 10 and 66 KB of 451 KB on Android 16.
- **`exit-info` and ANR.** While the hung process survives there is no record. A force-stop records reason 10 (user requested), keeping a `trace=` path to the ANR file. Reason 6 appears when the system kills the process for the ANR. The shell cannot read the trace files.
- **`exit-info` history** held 16 records for the package after 65 provoked faults.
- **Android 10** has no `exit-info` command.

**Not verified:** root on Android 16 (the image refuses it), the shell's access on a `user` build of Android 10, Android 11 to 15, physical devices, ANRs other than broadcast ones in this matrix, how long dropbox and tombstone files are retained.

**Impact on [ADR-0008](adr/0008-async-core-thread-bridged-adapters.md):** none.

**Impact on the `CrashSentinel` port:**
- Detection comes from the live log streams (S-01). Evidence (stack, tombstone, ANR traces) is collected after the event, from sources probed at run time: none can be assumed present.
- Read dropbox soon after the event and treat it as enrichment, not as the crash counter.
- Use `exit-info` (Android 11 and later) to reconcile process deaths, for example after a gap in the stream.
- Read tombstone files when the device allows it, without depending on it; `adb bugreport` can collect them at the end of a session.

Golden sample candidates, in `~/bombarda-spikes/s01-s03/samples/{android16,android10}/`, to be reviewed and committed in M1: `tombstone_00.txt`, `anr-trace.txt`, `dropbox-{data_app_crash,data_app_native_crash,data_app_anr,SYSTEM_TOMBSTONE}.txt`, `exit-info-*.txt`, `logcat-buffer-{crash,main-system,events}.log`.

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

**Outcome** (2026-12-08, emulator 37.3.10 with a Google Play x86_64 system image, Android 16 / API 36.1, `user` build, `adb root` refused)

**Conclusion: feasible with limits.** On a non-root device and without TLS inspection, a CONNECT proxy can pace the **new connections** an app opens to each host. It cannot guarantee a **request** rate, and it does not see every client. The anti-DoS wording of specification §8 can only be met as best effort.

*Method*
- Throwaway app (`targetSdk` 35, outside the repository) sending HTTPS requests from OkHttp 4.12, `HttpURLConnection`, the platform `HttpEngine` (Cronet), WebView, `HttpURLConnection` with `Proxy.NO_PROXY` and a raw `SSLSocket`, mostly to `https://www.gstatic.com/generate_204`.
- Two limiters: a throwaway asyncio CONNECT proxy and a mitmproxy 12.3.1 addon with `--ignore-hosts '.*'`, both listening on the host loopback only.
- Three ways to route traffic: `settings put global http_proxy 10.0.2.2:<port>`; `adb reverse` plus `http_proxy 127.0.0.1:<port>`; the emulator option `-http-proxy`.
- One run per case: read the figures as indicative.

*Client behavior with the global proxy*

| Client | Uses the proxy | Interception, no trusted CA | Proxy refuses the tunnel (429) | Nothing listening |
|---|---|---|---|---|
| OkHttp | yes | `SSLHandshakeException` | `IOException` | `ConnectException` |
| `HttpURLConnection` | yes | `SSLHandshakeException` | **connects directly** | **connects directly** |
| `HttpEngine` (Cronet) | yes | `ERR_CERT_AUTHORITY_INVALID` | `ERR_TUNNEL_CONNECTION_FAILED` | `ERR_PROXY_CONNECTION_FAILED` |
| WebView | yes | handshake refused | `ERR_TUNNEL_CONNECTION_FAILED` | not tested |
| `HttpURLConnection` + `NO_PROXY` | **no** | — | — | — |
| Raw `SSLSocket` | **no** | — | — | — |

With interception off, CONNECT tunnels pass and all requests succeed. No user CA was installed, so the rule that apps targeting API 24+ ignore user CAs was not exercised.

*Measurements* (limit applied to the target host only)

| Limiter | Client and connection use | Requests | Tunnels | Time | Result |
|---|---|---|---|---|---|
| 2 tunnels/s, delay | OkHttp, HTTP/2 reuse | 60 | 6 | 2.6 s | 60 ok, **not limited** (~23 req/s) |
| 2 tunnels/s, delay | `HttpURLConnection`, keep-alive | 60 | 6 | 2.8 s | 60 ok, **not limited** |
| 2 tunnels/s, delay | `HttpURLConnection`, one connection per request | 30 | 30 | 14.9 s | 30 ok, ~2 req/s, median latency 3.0 s |
| 2 tunnels/s, delay | OkHttp, `Connection: close` | 30 | 30 | 14.7 s | 30 ok, median latency 3.0 s |
| mitmproxy addon, 2 CONNECT/s | `HttpURLConnection`, one connection per request | 30 | 30 | 15.3 s | 30 ok, peak 2 CONNECT/s |
| 2 tunnels/s, 1.5 s client timeout, 12 parallel | OkHttp | 24 | 3 | 3.0 s | 3 ok, 21 timeouts |
| 2 tunnels/s, 1.5 s client timeout, 12 parallel | `HttpURLConnection` | 24 | 3 | 3.0 s | 24 ok, **most bypassed the proxy** |
| 2 tunnels/s, refuse with 429 | `HttpURLConnection` | 30 | 2 | 1.1 s | 30 ok, **bypassed the proxy** |
| 2 tunnels/s, refuse with 429 | OkHttp | 30 | 1 | 0.2 s | 1 ok, 29 errors |
| 2 TLS records/s | `HttpURLConnection` (HTTP/1.1) | 30 | 6 | 17.9 s | 30 ok, ~1.7 req/s |
| 2 TLS records/s | `HttpEngine` (HTTP/2) | 30 | 6 | 21.2 s | 30 ok, ~1.4 req/s |
| 2 TLS records/s | OkHttp (HTTP/2) | 30 | 8 | 45.0 s | 16 ok, 14 `SocketTimeoutException` |
| 10 TLS records/s | OkHttp (HTTP/2) | 100 | 21 | 23.5 s | 81 ok, 19 timeouts |

The "TLS records" rows pace client-to-server application-data records, whose 5-byte header is in clear. This slows requests on reused connections without decrypting, but protocol control frames are paced too, which broke OkHttp over HTTP/2. Not recommended as a default.

*Routing options*
- `adb reverse` plus `127.0.0.1` worked and limited as above. It needs no host address reachable from the device, so it is the candidate route for physical devices (not tested on one).
- `-http-proxy` sent **all** the TCP traffic of the five cases that were run (OkHttp, `HttpURLConnection`, `NO_PROXY`, raw socket, Cronet) through the proxy, without touching device settings, and failed closed when the proxy was down or refused. The proxy sees IP addresses, not host names. Emulator only, and only when the emulator is started with it.

*Side effects and teardown*
- `adb` kept working with the proxy set, including with nothing listening.
- The proxy is device-wide: Google and system services also went through it. It cannot tell which app opened a tunnel, so limits are per host, not per app.
- Setting `http_proxy` also creates `global_http_proxy_host`, `global_http_proxy_port`, `global_http_proxy_exclusion_list` and `global_proxy_pac_url`.
- **`settings delete global http_proxy` does not remove the proxy**: it stayed in effect, even after a reboot. `settings put global http_proxy :0` removes it at once; deleting the five keys afterwards left a clean table that survived a reboot.
- If Bombarda dies mid-run the proxy stays set, across reboots, and OkHttp and Cronet clients lose the network while `HttpURLConnection` keeps working. With `adb reverse`, dropping the adb transport removes the mapping but not the setting, with the same effect.

*Limits to carry into the decision*
1. Caps new connections per host, not requests; connection reuse and HTTP/2 make the cap ineffective.
2. Without `-http-proxy`, only clients that honor the system proxy are covered.
3. The limiter must never refuse, and long delays leak through `HttpURLConnection`.
4. Delays reach the app as latency and timeouts, which can change what a session finds.
5. TCP only: UDP and QUIC are not covered by a CONNECT proxy (not tested).

*Proposal for the later decision*
- Define `--polite` as best effort: a CONNECT proxy that only delays new tunnels, per host, routed through `adb reverse`, and a warning that states what it does not cover.
- Pace Bombarda's own actions as well, since that does not depend on the client stack (not tested here).
- Teardown: save the previous proxy value; restore it, or write `:0` and delete the keys; record that the proxy was set, so the next run or `doctor` can repair a device left behind.
- S-05: a proxy that returns errors is not a reliable network cut, because `HttpURLConnection` goes around it.

*Not tested:* physical devices, other Android versions, a user-installed CA, mitmproxy upstream mode, QUIC, NDK or Flutter clients, connections already open when the proxy is set, host matching by SNI, an on-device `VpnService`.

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
