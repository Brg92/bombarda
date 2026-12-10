# Technical Spikes

> Short, time-boxed experiments to reduce uncertainty **before** writing product code.
> They are run with manual `adb` commands or throwaway scripts outside the repo. Record the outcome below.

Spikes assigned to **M0** can change the architecture and must be completed to close Milestone 0. The others run at the start of the milestone that needs them.

**Golden samples and personal data.** Samples committed as golden test data ([ADR-0019](adr/0019-testing-strategy.md)) must contain no personal data:
- UI dumps and screenshots come only from sample projects with fake data, never from apps signed in to a real account;
- logcat samples recorded on an emulator image without personal accounts may keep the unfiltered stream, because the sentinel reads it unfiltered ([domain model §5.1](06-domain-model.md#51-needed-in-m1), "No PID filter"); samples from a physical or signed-in device keep only the target app's process and the system lines that report its crashes (ANR report, native crash dump). Every sample is reviewed by hand before the commit;
- prefer an emulator or a device without personal accounts for all spikes that record samples.

**Committed samples** (M1-9, 2026-12-09). The golden sample candidates of S-01, S-03 and S-07 named below are committed under `tests/golden/android/`; [its manifest](../tests/golden/android/MANIFEST.toml) records the origin, Android version, device type, tool and redaction of each file. Package names of the stock emulator images are kept. The other logcat samples were filtered by the capture script, so six unfiltered streams from the S-01 raw runs are committed too (`logcat-unfiltered-*`), two of them from a trial run that is not among the candidates; the manifest gives the source of each. The `dumpsys` outputs lost the two header lines that the capture script had added. Excluded:
- the two `README.md` files of the sample folders: they describe the captures and are not samples;
- `exit-info-2-*` to `exit-info-5-*` of Android 10: byte-for-byte copies of `exit-info-1-after-java.txt`, the error of a command that Android 10 does not have.

| ID | Question | Timebox | Milestone | Outcome |
|---|---|---|---|---|
| S-01 | Reliable asynchronous logcat stream? | 0.5 d | M0 | **Criterion met** (50 of 50 Java crashes, Android 16 and 10), but logcat alone loses crashes when the app floods the log: `events` is a second signal ([S-01](#s-01--asynchronous-logcat)) |
| S-02 | Extracting and reinstalling split APKs | 0.5 d | M2 | **Done**: split APKs can be pulled (Android 17) and reinstalled (Android 10 and 16) without root; ADR-0009 stands, but `Success` does not prove a complete set ([S-02](#s-02--split-apks)) |
| S-03 | Crash detection on **non-root** devices | 1 d | M0 | **Done**: Java, native and ANR are detectable without root on Android 10 and 16; no single source is complete, dropbox is enrichment only ([S-03](#s-03--crashes-on-non-root)) |
| S-04 | App pinning via adb without user interaction | 0.5 d | M7 | Pending (M7) |
| S-05 | Cutting the network without losing the adb connection | 0.5 d | M4 | Pending (M4) |
| S-06 | Feasibility of `--polite` (rate-limiting) | 1 d | M0 | **Feasible with limits**: paces new connections per host, not requests; best effort, [ADR-0023](adr/0023-polite-best-effort.md) ([S-06](#s-06----polite)) |
| S-07 | UI tree quality: Views, Compose, Flutter, WebView | 1 d | M0 | **Done**: usable trees for Views, Compose, Flutter with semantics and WebView (from the second dump); canvas screens give nothing; rules in [ADR-0025](adr/0025-ui-tree-rules.md) ([S-07](#s-07--ui-tree)) |
| S-08 | Post-login emulator snapshots | 0.5 d | M5 | Pending (M5) |
| S-09 | Local LLM: can a small model navigate? | 1 d | M0 | **Yes, on a simple login**: `qwen2.5:7b` passed 5 of 5 runs at about 2 s per step; the screenshot fallback is usable but weak ([S-09](#s-09--local-llm)) |
| S-10 | R8 retrace from CLI and Java prerequisites | 0.5 d | M2 | **Done**: `retrace` ships with cmdline-tools 4.0 and later; require Java 17; about 0.5 s per trace; a mapping of another build is applied silently, and only the map id reveals it ([S-10](#s-10--retrace)) |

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

**Outcome** (2026-12-10; physical Pixel phone, Android 17 / API 37, arm64, 420 dpi, user build; x86_64 emulators, Android 16 `BE4B.251210.005` user and Android 10 `QSR1.211112.011` userdebug; bundletool 1.18.3)

**Split APKs can be pulled and reinstalled without root, and `.apks` can be unpacked without bundletool, provided the selection reads `toc.pb` and refuses what it does not know.** A successful `install-multiple` does not prove that the set is complete.

**Pull from the device.** `pm path` returns `base.apk` first, followed by the splits (`split_config.<abi|density|language>`, `split_<feature>`, `split_<feature>.config.*`). Close to half of the packages on the phone were split; the largest had 53 files. `adb pull` as the shell user copied four split apps (5 to 53 files, up to 955 MB in 26 s) with SHA-256 identical to the files on the device. All files of one app had the same signer and `versionCode`. The set is specific to the device: it holds one ABI, one density and the device languages. Two arm64 sets installed on the Android 16 emulator (which translates arm64) and failed on Android 10 x86_64 with `INSTALL_FAILED_NO_MATCHING_ABIS`.

**`adb install-multiple`.** Tested on the emulators with a throwaway app bundle (ABI, density and language splits, one install-time and one on-demand feature).

| Case | Android 10 | Android 16 |
|---|---|---|
| complete set; reinstall of the same version, with or without `-r`; upgrade | Success | Success |
| only the base | **Success**, crash at launch | `INSTALL_FAILED_MISSING_SPLIT` |
| density split missing | **Success**, crash at launch | `INSTALL_FAILED_MISSING_SPLIT` |
| ABI split of the base or of a feature missing | **Success** | `INSTALL_FAILED_MISSING_SPLIT` |
| install-time feature or asset pack missing | **Success** | **Success** |
| base missing | `INSTALL_FAILED_INVALID_APK: Full install must include a base package` | same |
| base ABI split for arm64 instead of x86_64, the feature split still x86_64 | Success | Success |
| both ABI splits, or extra language and density splits | Success | Success |
| every file of the `.apks` (all variants) | `INSTALL_FAILED_INVALID_APK: Split config.arm64_v8a was defined multiple times` | same |
| two different files with the same name | the last one silently replaces the first | same |
| one split from another version | `INSTALL_FAILED_INVALID_APK: … version code 2 inconsistent with 1` | same |
| one split signed with another key | `INSTALL_FAILED_INVALID_APK: … signatures are inconsistent` | same |
| other signing key over the installed app | `INSTALL_FAILED_UPDATE_INCOMPATIBLE` | same |
| downgrade with `-r` | `INSTALL_FAILED_VERSION_DOWNGRADE` | same |
| downgrade with `-r -d` | Success (userdebug build) | `INSTALL_FAILED_VERSION_DOWNGRADE` (user build, app not debuggable) |
| set built for a higher SDK | `INSTALL_FAILED_OLDER_SDK` | not tested |
| truncated file | `INSTALL_PARSE_FAILED_NOT_APK` | same |

The launch crashes were `Resources$NotFoundException` on a drawable that the test app has only in density folders; other apps may fail later or not at all. The test app loads no native library, so a missing ABI split did not show at launch.

**`.apks` without bundletool.** A throwaway selector (standard library only, about 140 lines, reading the protobuf wire format of `toc.pb`) was compared with `bundletool extract-apks`:

- 193 device profiles (SDK 24 to 37, six ABI lists, 120 to 700 dpi, five locale lists): 168 identical selections, 25 refused by both, none different.
- Install-time asset pack, universal archive and an archive built for one device then used on others: same result as bundletool. `install-apks` and the selector left the same files installed on both emulators.
- Texture compression targeting and a conditional module: the selector refuses them; bundletool selects them.
- The first version of the selector had five defects: it silently dropped install-time asset packs, ignored the `alternatives` of the SDK and density targeting (accepting archives built for another device), could pick the wrong density depending on input order and refused universal archives. Only the comparison with bundletool showed this.

File names alone are not enough: install-time and on-demand features are named alike, each module has one file per SDK range (`_2`, `_3`) and asset packs sit in `asset-slices/`.

**Verdict:** ADR-0009 stands; no bundletool fallback in v0.1. This holds under these conditions for M2-6:

- Select from `toc.pb`, including its asset slice sets and the `alternatives` of each targeting.
- Fail with a clear message on an unknown targeting dimension, a conditional module, a targeted asset pack or an archive without `toc.pb`.
- Check the selection against bundletool in tests, with fixtures built by bundletool.
- In `-p` mode reinstall every file that `pm path` returns, never a subset, and keep the file names.
- Check that the set is complete before installing it, and do not take `Success` as proof: on Android 10 an incomplete set installs and can crash at launch, which would be reported as a crash of the app. The set must hold every file that `pm path` returns, or every file the `.apks` selection yields. As a second check, each name in a `requiredSplitTypes` must appear in the `splitTypes` of a file of the set; this covers ABI and density, not language splits, whole features or asset packs.

**Unsupported in v0.1**, to be rejected with a clear message:

- `.apks` with a targeting dimension other than ABI, density, language and SDK version (texture compression was tested; device tier and country set were not);
- `.apks` with a conditional module or a targeted asset pack;
- `.apks` without `toc.pb`;
- `.xapk` and `.apkm` ([ADR-0009](adr/0009-package-formats.md)).

**For M3.** Native libraries of a split app are in the ABI splits, not in the base, so stack detection (M3-2) must look there.

**Limit of the physical phone run.** The phone was used only to read: `pm path` and `adb pull`. Nothing was installed on it, so the behaviour of `install-multiple` on Android 17, including whether it rejects an incomplete set, is not verified.

**Not covered:** Android 11 to 15, standalone APKs (`minSdk` below 21), work profiles.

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

**Outcome** (2026-12-08, emulator 37.3.10 with a Google Play x86_64 system image, Android 16 / API 36.1, `user` build)

**Views, Compose, Flutter with semantics and WebView give usable trees; canvas-drawn screens give nothing.** Three results constrain the design: a WebView is empty in the first dump, some password fields expose their value, and the state hash of the [domain model](06-domain-model.md) holds only in part.

*Method*
- Two throwaway debug apps outside the repository: Kotlin (`minSdk` 26, framework widgets, Compose UI 1.13, a WebView with local HTML) and Flutter 3.27.4. Fake data only.
- Each screen was started in a fresh process and dumped twice with `adb shell uiautomator dump` and with uiautomator2 3.9.0 `dump_hierarchy`, each also in compressed mode.
- A throwaway pruner kept the app's visible nodes that are interactive or carry a text, description or hint, moved a control's label up from its non-interactive children, and wrote one line per node (role, label, id, centre).
- Tokens are estimated as characters / 4, not counted with a tokenizer.

*Tree quality and size* (second dump; node counts and metrics from `uiautomator dump`)

| Screen | App nodes | Actionable | Labelled | Raw tokens, `adb` / u2 | Pruned tokens | Largest unlabelled leaf |
|---|---|---|---|---|---|---|
| Views form with list | 30 | 6 (u2: 20) | 20 | 2,829 / 6,705 | 201 | 1% |
| Compose form with list | 38 | 19 | 19 | 3,399 / 7,447 | 168 | 4% |
| Compose form with test tags as ids | 38 | 19 | 19 | 3,406 / 7,454 | 178 | 4% |
| Flutter form with list | 31 | 17 | 16 | 2,814 / 6,767 | 146 | 1% |
| Flutter form, semantics excluded | 8 | 0 | 0 | 737 / 4,235 | 0 | 100% |
| WebView page, first dump | 5 | 1 | 0 | 472 / 3,907 | 4 | 95% |
| WebView page, second dump | 34 | 7 | 20 | 3,080 / 6,842 | 172 | 0% |
| Login, Views | 9 | 4 | 5 | 855 / 4,355 | 42 | 0% |
| Login, Compose | 23 | 5 | 6 | 2,056 / 5,849 | 54 | 4% |
| Login, Flutter | 13 | 4 | 5 | 1,191 / 4,786 | 34 | 0% |
| Dialog with one button | 6 | 1 | 2 | 563 / 4,015 | 14 | 0% |
| Text only | 5 | 0 | 1 | 475 / 3,911 | 9 | 0% |
| Signature pad, Views `Canvas` | 5 | 0 | 0 | 468 / 3,904 | 0 | 95% |
| Signature pad with two real buttons | 8 | 2 | 2 | 734 / 4,223 | 12 | 90% |
| Signature pad, Compose `Canvas` | 6 | 0 | 0 | 558 / 4,014 | 0 | 100% |
| Signature pad, Flutter `CustomPaint` | 8 | 0 | 0 | 737 / 4,235 | 0 | 100% |
| Canvas inside a WebView | 8 | 0 | 1 | 732 / 4,229 | 5 | 95% |

Pruning removes at least 92% of the raw `adb` tokens on every screen. The uiautomator2 XML is larger because it is indented and includes System UI (28 nodes) and, when open, the keyboard.

*Per stack*
- **Views:** resource ids present; `INVISIBLE` and `GONE` views absent; an empty `EditText` repeats its hint in `text`.
- **Compose:** no resource ids unless the app sets `testTagsAsResourceId` (then the bare tag, without a package prefix). The clickable node is often a plain `View`, with the label and even the `Button` class on non-clickable children; a `Switch` is a `View` that is only recognizable as checkable.
- **Flutter:** labels are in `content-desc`, not `text`; the tree was complete from the first dump. The `IconButton` tooltip did not appear. `Semantics(identifier:)` becomes a resource id on a wrapper node, which pruning has to carry down to the control (the throwaway pruner lost it). No class name in the tree says "Flutter". With semantics excluded the tree is empty, like a canvas.
- **WebView:** the first dump after launch holds only the empty `WebView` node, even after a 2.5 s wait; the next one holds the page (3 of 3 runs per tool). HTML `id` becomes the resource id, `display:none` content is absent, a clickable `div` without a role is not marked clickable, and a checkbox is not marked checkable. `uiautomator dump` lists content below the fold with zero height; uiautomator2 omits it. In 5 of 12 runs uiautomator2 reported the canvas element 13 px tall instead of full screen, still so in the following dump; no `adb` run did.
- **Canvas:** one unlabelled leaf; painted text and buttons do not exist in the tree.

*The two dump tools*

| | `uiautomator dump` | uiautomator2 |
|---|---|---|
| Time per dump | 1.9–2.1 s | 0.06–0.13 s (connecting, agent start included: 0.6 s) |
| Screen with text changing every 100 ms | fails after 11 s, `could not get idle state` | works |
| Compressed mode | drops layout containers (Views form: 30 → 23 nodes) | no effect on node counts |
| `ListView` rows | not clickable with 30 rows, clickable with 3 | clickable with 30 rows |

The two cannot run together: while the agent is alive, `uiautomator dump` crashes with `UiAutomationService ... already registered`, produces no dump and logs a `FATAL EXCEPTION` without a `Process:` line in the crash buffer.

*uiautomator2 footprint on the device*

| Step | Effect |
|---|---|
| Connect and dump | pushes `/data/local/tmp/u2.apk` (3.7 MB) and runs it with `app_process`; no package installed; `accessibility_enabled` is 1 while it runs |
| Client exits | the agent process ends within 2 s; the file stays |
| `set_text` on a selector | nothing installed |
| `send_keys` (also `clear_text`, `send_action` by their code) | installs `com.github.uiautomator2` and makes its `AdbKeyboard` the default input method; both persist after the client exits |

Removal: `python -m uiautomator2 -s <serial> purge` uninstalled the package, removed the file and left the previous keyboard as default. Only an empty `/data/local/tmp/u2/` directory remained.

*Password fields* (same result with both tools; the value was masked on screen unless stated)

| Field | `password` attribute | Value in the dump |
|---|---|---|
| Views `textPassword` | true | bullets; **last character in clear** right after typing |
| Views, revealed by the user | **false** | **clear** |
| Compose `TextField` + `PasswordVisualTransformation` | true | bullets |
| Compose, same field revealed | true | **clear** |
| Compose `SecureTextField` | true | **clear** |
| Compose password keyboard type, no masking (shown on screen) | **false** | **clear** |
| WebView `<input type="password">` | true | **clear** |
| Flutter `obscureText` | true | bullets |
| Flutter, revealed | **false** | **clear** |

Turning the system "show passwords" settings off removed only the last-character exposure of Views (checked with `uiautomator dump`).

*Impact on [ADR-0021](adr/0021-masking-known-secrets.md)*
- The dump cannot be relied on to mask. The adapter must discard the `text` of every `password` node and mask configured values in all other text, and raw XML is captured text: it must not be logged or stored unmasked.
- The attribute alone does not identify sensitive screens: a revealed Views or Flutter field loses it. Matching the configured values covers that case, as long as the value appears verbatim.
- Bullets still reveal the length.

*Threshold proposal for [ADR-0016](adr/0016-llm-input-text-first.md)*

A pruned tree is **uninformative** when either:
1. it has no actionable node (clickable, long-clickable, checkable or text input; scroll containers do not count) **and** no label, the WebView document title not counted; or
2. a visible leaf with no text, description or hint, other than a text input, covers **50% or more** of the app window.

A `WebView` without children is dumped again before judging. On these screens the largest unlabelled leaf was at most 4% where the tree was usable and at least 90% where it was not (except the 13 px case, caught by rule 1). A count of interactive nodes does not work: the signature pad with two buttons has more than the one-button dialog. Neither does the share of the screen covered by useful nodes: both have 2%. The rules were fitted on these same screens, so this is not an independent validation.

ADR-0016 also names a "detected Flutter/game/canvas stack" as a trigger. Flutter with semantics gives a usable tree, so the tree should decide, not the stack. This needs an amendment to the ADR, not made here.

*Impact on `UINode` and `UiStack`*
- `UINode` needs a `hint`; the label of a control is `text`, `description` or `hint`, depending on the stack.
- `NodeRole` cannot come from the class name alone (Compose); it needs traits and the children's classes.
- The `text is None` invariant for `PASSWORD` nodes is necessary and the adapter has to enforce it.
- `NodeSelector` cannot be built for some controls (3 of 19 in Compose without tags, 4 of 17 in Flutter have neither label nor id); commands must work with coordinates alone.
- `ScreenState.stacks` can detect Compose (`ComposeView`) and WebView from the tree, not Flutter, which has to come from static analysis (not tested). The tree does not tell a canvas from Flutter without semantics.
- The assumption of [§8](06-domain-model.md#8-spike-outcomes) that Views and Compose expose an id or description holds for Views, not for Compose by default.

*Impact on the state hash* (recipe of §3.2, applied to the pruned tree)
- Held: scrolling a list, ticking a checkbox and typing text keep the hash (Views, Compose, Flutter).
- A list of 3 rows differs from one of 30 (Views, Compose): a short list is not scrollable, so the container changes. Ignoring scroll containers made Compose equal; Views also needed row clickability ignored.
- Revealing a password changes the hash in Views and Flutter, because the attribute disappears.
- The same Views screen hashes differently with the two tools: one dump source per session, and golden tests per source.
- All screens with an empty tree share one hash, and so do different pages in the first WebView dump. In a single-activity app `screen_label` does not separate them: opaque screens should not count as one visited state, and a first WebView dump should never be hashed.
- By construction, without ids two screens of the same shape and different texts collide (not measured).

*For the `UIAdapter` (M4):* use uiautomator2 for dumps (faster, works on busy screens), type with `set_text` instead of `send_keys` to avoid installing a keyboard (not tested on Compose, Flutter or WebView), purge at the end of a session, and select the app's window before pruning.

*Not tested:* physical devices, other Android versions, vendor builds, release or R8 builds, AppCompat, Material and `RecyclerView` widgets, React Native, OpenGL or `SurfaceView` games, system and permission dialogs, popups and multiple windows, rotation, trees deeper than the uiautomator2 default of 50, non-ASCII text, remote web pages and iframes, other accessibility services running, and whether a model can navigate with the pruned format (S-09).

Golden sample candidates, in `~/bombarda-spikes/s07/samples/` with a `README.md` (not committed), to be reviewed before any commit:
- `views/`: `views-{form,sparse-dialog,sparse-textonly,busy-spinner,busy-ticker}`
- `compose/`: `compose-{form,form-testtags}`
- `flutter/`: `flutter-{form,form-excluded-semantics,login,canvas}`
- `webview/`: `webview-{page,canvas}`, their `first-dump` variants, `webview-canvas.transient-bounds`
- `canvas/`: `canvas-{signature,toolbar,compose}`
- `login/`: empty Views and Compose logins, typed, masked and revealed password states per stack, and `show-passwords-off/`
- `variants/`: list length, scroll, checkbox and typed-text states

Files end in `.adb.xml` or `.u2.xml` (most screens also `-compressed`); `busy-ticker` exists only for uiautomator2.

### S-08 — Emulator snapshots
- `adb emu avd snapshot save/load <name>`: restore times, headless compatibility (`-no-window`), KVM on Pop!_OS.

### S-09 — Local LLM
- The dummy app does not exist yet: use substitute apps outside the repository (installed apps or sample projects with Views, Compose, WebView, a login screen and a custom Canvas screen). Substitutes are throwaway and are not committed.
- With Ollama (e.g. qwen2.5 7B / llama3.1 8B) and a pruned tree of the target app: does the model produce valid JSON commands and get past the login?
- Latency per step and malformed output rate. Comparison with a cheap cloud model.
- Also try a local vision-capable model on the opaque Canvas screen (crash OPQ-01) to validate the screenshot fallback of ADR-0016 without a cloud provider.

**Outcome** (2026-12-09, emulator 37.3.10 with a Google Play x86_64 system image, Android 16 / API 36.1, `user` build; Ryzen 7 8745HS, integrated Radeon 780M, 32 GB RAM, Pop!_OS 22.04)

**Yes, on a simple login screen: both local models got past it in every run of the baseline format.** `qwen2.5:7b` takes about 2 s per step; the vision model is 5 times slower on text and needs a median of 22 s or more per screenshot. The screenshot fallback works in part. The evidence is one login screen and one canvas screen.

*Method*
- Ollama 0.40.21 unpacked in user space, cloud features off, **Vulkan** backend on the 780M with all layers on the GPU. Ollama drops integrated GPUs by default and needed `OLLAMA_IGPU_ENABLE=1`. The backend is the one reported by the server log (`vulkaninfo` was not installed). llama.cpp was not needed.
- Models, both Q4_K_M: `qwen2.5:7b` (4.7 GB) and `qwen3-vl:4b` (3.3 GB, vision, a "thinking" model).
- The Views login of the S-07 sample app and the S-07 pruner. A throwaway script sent the goal, the last 8 commands and the pruned tree (315–561 prompt tokens), validated the JSON reply (tap, text or back), executed it, and stopped on success or after 15 steps. Configured values were masked, the text of the password node discarded, and the `{{username}}` / `{{password}}` placeholders substituted only when typing.
- The sample app accepts any input, so the harness judged success: the app greets the configured username and the password field holds a value of the right length.
- Each model ran with the JSON only requested in the prompt, and with decoding constrained to the JSON schema. Temperature 0.2, fixed seeds. Runs are very similar to each other: they show repeatability more than robustness.
- The emulator rendered in software, leaving the GPU to the model. Other desktop applications were running (6.5–8.7 GiB of RAM available, 10–13 GiB of swap in use).

*Login*

| Model | Decoding | Passed | Steps per run | Seconds per step, median (max) | Invalid replies |
|---|---|---|---|---|---|
| `qwen2.5:7b` | prompt only | 5/5 | 12, 11, 3, 3, 3 | 2.0 (2.5) | 0 of 32 |
| `qwen2.5:7b` | constrained | 5/5 | 12, 11, 3, 3, 3 | 1.9 (2.5) | 0 of 32 |
| `qwen3-vl:4b` | prompt only | 5/5 | 3, 3, 3, 3, 3 | 10.6 (28.9) | 0 of 15 |
| `qwen3-vl:4b` | constrained | 5/5 | 3, 3, 4, 3, 3 | 10.4 (75.3) | 1 of 16 |

Three steps is the minimum. Times exclude the first model load (20–24 s).

Two settings had to be corrected before measuring (one smoke run each, not counted):
- With the goal "sign in with the test account", `qwen2.5:7b` invented an email and a password although the system prompt named the placeholders. The goal now repeats them.
- `qwen3-vl:4b` thinks even with `think: false`. With a 200-token reply limit all 15 replies were empty; with 2,048 tokens one reply still hit the limit.

`qwen2.5:7b` typed `{{password}}}` or `{{username}}}` in 4 of the 15 text commands of each mode; these are the 12 and 11 step runs. Such a reply is valid JSON and matches the schema, so neither validation nor constrained decoding catches it.

*Command format* (`qwen2.5:7b` only; same loop, seeds and temperature)

- **Baseline:** `{"action": "text", "x": …, "y": …, "text": "{{password}}"}`
- **A, structured field:** `{"action": "text", "x": …, "y": …, "secret": "username" | "password"}`, or `"value": "<literal>"` for other text
- **B, numbered nodes and structured field:** `{"action": "text", "target": <n>, "secret": …}`; screen lines are numbered instead of carrying coordinates, and taps use `target` too

A and B also reword the goal to ask for the `secret` field.

| Format | Decoding | Passed | Steps per run | Median s | Invalid replies | Stray braces |
|---|---|---|---|---|---|---|
| Baseline | prompt only | 5/5 | 12, 11, 3, 3, 3 | 2.0 | 0 of 32 | 4 of 15 |
| Baseline | constrained | 5/5 | 12, 11, 3, 3, 3 | 1.9 | 0 of 32 | 4 of 15 |
| A | prompt only | 5/5 | 4, 4, 4, 3, 4 | 2.1 | 4 of 19 | 0 of 10 |
| A | constrained | 5/5 | 3, 3, 3, 3, 3 | 2.1 | 0 of 15 | 0 of 10 |
| B | prompt only | **0/5** | 15 in every run | 1.1 | 0 of 75 | 0 of 20 |
| B | constrained | **0/5** | 15 in every run | 1.2 | 0 of 75 | 0 of 20 |

- **A** removed the stray braces and, constrained, took the minimum number of steps in every run.
- The 4 invalid replies of A without constraint were the first step of 4 runs, where the model answered with the whole plan (three correct commands) instead of one.
- **B** failed because the model typed the password into node 2, the email input, every time (10 of 10 in each mode), after which it tapped "Log in" until the limit. The `secret` field itself was always well formed, and A shows it works. Numbered targets were not tried with the baseline format, nor with other wording, so this is one negative result and not a verdict on numbered targets.

*Vision on the canvas screen*

The pruned tree of the Views signature pad is empty. A full-resolution screenshot was sent to `qwen3-vl:4b`, asking once for pixel coordinates and once for a 0–1000 scale; 3 runs per request. Only this screen was captured: it has no password field ([ADR-0021](adr/0021-masking-known-secrets.md)).

| Request (hit = inside the painted target) | Pixels | 0–1000 scale |
|---|---|---|
| "Propose one tap" (anywhere on the canvas) | 3/3 | 3/3 |
| Painted "Accept" button | 1/3 | 2/3 |
| Painted "Clear" button | 1/3 | 3/3 |
| Signature line (±80 px) | 0/3 | 1/3 |
| Seconds per call, median (max) | 60 (125) | 22 (40) |

- **A tap inside the drawable area:** 12 of 12 on the 0–1000 scale; 9 of 12 in pixels (2 fell below the canvas, 1 reply hit the 3,000-token limit). The first request is easy to satisfy, since the canvas fills the window.
- The screenshot took about 2,630 prompt tokens. With a 4,096-token context the thinking was cut off and replies came back empty; the figures use 8,192.
- Repeated calls reused the processed image. The first one spent 16 s on it, which a real session, with a new screenshot each time, would pay at every step.

The screenshot fallback of [ADR-0016](adr/0016-llm-input-text-first.md) is **usable but weak** locally: enough to reach large painted controls, slowly and not reliably. The OPQ-01 crash itself was not reproduced.

*Recommendation for the documentation ([ADR-0018](adr/0018-no-default-llm.md))*
- Local model: **`qwen2.5:7b`** (Ollama), with format A and constrained decoding. It has no vision, so opaque screens get deterministic chaos only.
- When opaque screens matter: `qwen3-vl:4b`, which also passed the login but is much slower. Request coordinates on a 0–1000 scale, which worked better here.
- Mention that an integrated AMD GPU needs `OLLAMA_IGPU_ENABLE=1`.
- Treat both as provisional until they are tried on the test app (M5).

*Impact on `NavigatorPort`* ([§5.2](06-domain-model.md#52-arriving-later)): the port signature holds. For the LLM adapter:
- **Output format:** text commands carry either a `secret` name, taken from `NavigationRequest.placeholders`, or a literal `value`. This maps onto `TextTemplate` without parsing a string, as [§2.2](06-domain-model.md#22-secrets-and-text-input) requires.
- **Targets:** ask for coordinates. The adapter would derive the `NodeSelector` from the node at that point (not built here).
- Use constrained decoding where the provider offers it, and still validate every reply. An invalid reply must not become an empty `commands`, which means "nothing useful to do here": retry or raise.
- Either accept a list of commands or constrain to one; `commands` is already a tuple.
- Send `recent`: with the password text discarded, the screen looks the same before and after typing the password.
- Time limit, reply limit and context size must be configurable per model, and `think: false` cannot be assumed to work.
- Convert vision coordinates according to the model's convention.
- A secret can land in the wrong field, as in B, and be shown in clear. `ScreenState.sensitive` must keep relying on the values as well as on password nodes.

*Not tested:* a cloud model (no API key was provided), llama.cpp, CPU-only speed, navigation on Compose, Flutter or WebView screens, a login that rejects wrong credentials, flows over several screens, other temperatures, smaller screenshots, physical devices.

Throwaway scripts and per-step logs are in `~/bombarda-spikes/s09/` (not committed).

### S-10 — Retrace
- Availability of `retrace` in cmdline-tools / R8, required Java version, input/output format, time per stacktrace.

**Outcome** (2026-12-10, Pop!_OS 22.04, Ryzen 7 8745HS, 27 GiB RAM; no device)

**`retrace` works from the command line and is fast enough to run once per crash.** The cmdline-tools launcher requires Java 17 (the R8 jar alone requires 11). The exit code does not say whether a trace was deobfuscated: a mapping of another build gives plausible, wrong frames with exit code 0, and only the R8 map id reveals it.

| Component | Versions tried |
|---|---|
| cmdline-tools | 24.0 (R8 9.6.0-alpha15), unpacked outside the SDK; this host has none installed |
| R8 jar from Google Maven | 9.6.1 |
| `build-tools/<version>/lib/d8.jar` | 34.0.0, 35.0.0, 36.0.0, 36.1.0 (R8 8.2.2, 8.6.2, 8.10.9, 9.0.3) |
| `r8.jar` of two Android Studio installs | R8 9.0.14, 9.5.29 |
| JDK | 8u514 (Ubuntu), 11.0.29 (Zulu), 17.0.21.1 (Ubuntu), 21.0.8 (JBR), 25.0.4.1 (JBR) |
| bundletool | 1.18.3 |

*Method*
- Throwaway classes compiled with `javac --release 11` and processed with R8 9.6.1 `--release`. The stack traces were produced by running the `--classfile` output on the JVM, with an inlined call chain, a `Caused by` chain and an obfuscated exception class. DEX output (`--min-api` 24 and 26) was used to inspect what an APK carries; frames for its mapping were written by hand.
- A second build with the same classes, shifted line numbers and one renamed method stood for "the mapping of another build".
- Older cmdline-tools releases were inspected only through the file listing of their zips (HTTP range requests).
- bundletool was run on a tiny resource-only module (`build-bundle`, `build-apks`, `extract-apks`, `install-apks` with a device id that does not exist).

*Availability*
- `cmdline-tools/<version>/bin/retrace` is in every stable release from 4.0 to 24.0 and in none of 1.0 to 3.0. It is a shell script that runs `com.android.tools.r8.retrace.Retrace` from `lib/retrace-classpath.jar`.
- The `bin/` of build-tools has no `retrace`, but `lib/d8.jar` contains the same class and gave the same output (34.0.0 to 36.1.0). It is not a documented entry point.
- The R8 jar from Google Maven (`com/android/tools/r8/<version>/r8-<version>.jar`, about 21 MB) works with `java -cp <jar> com.android.tools.r8.retrace.Retrace`.

*Java* (`Retrace` is Java 11 bytecode, class version 55, in every build above)

| Java | cmdline-tools 24.0 launcher | R8 jar or `d8.jar` | bundletool 1.18.3 |
|---|---|---|---|
| none | exit 1, on **stdout**: `ERROR: JAVA_HOME is not set and no 'java' command could be found in your PATH.` | no `java` to start | no `java` to start |
| 8 | exit 1, on stdout: `This tool requires JDK 17 or later. Your version was detected as 1.8.0_514.` | exit 1, on stderr: `UnsupportedClassVersionError` | `version`, `build-bundle` and `extract-apks` work; `build-apks` and `install-apks` fail with `UnsupportedClassVersionError` |
| 11 | exit 1, same message; works with `SKIP_JDK_VERSION_CHECK=1` | works | works |
| 17, 21, 25 | works | works | works |

- The launcher uses `$JAVA_HOME/bin/java` when `JAVA_HOME` is not empty, even if `PATH` has another one, and does not fall back when it is invalid (exit 1, `JAVA_HOME is set to an invalid directory`). Otherwise it uses `java` on `PATH`.
- bundletool's own classes are Java 8 bytecode, but libraries inside `bundletool-all` are Java 11. Its README and release notes state no minimum.
- `install-apks` was run only up to `Unable to find the requested device`.

*Command line*
- `retrace [options] <mapping> [stack-trace-file]`; without a file it reads stdin until it ends, and prints `Waiting for stack-trace input...` on **stdout** unless `--quiet` is given.
- `--version` prints one line on stdout, `Retrace <version> (build …)`, exit 0. `--help` prints that line and the options.
- `--quiet` does not suppress the result. `--verbose` writes signatures (`demo.Worker.void parse(int)`). `--regex <regexp>` replaces the line parser. `--verify-mapping-file-hash <mapping>` only checks the file: exit 1 if its content no longer matches its `pg_map_hash`, exit 0 with a warning if it has none; with a trace file as well it fails with `Too many arguments`.
- An unknown option prints `Error: Unknown option: …` on stderr and the trace is retraced anyway, with **exit code 0**.

*Stack trace input* (mapping of the same build)

| Input | Output | Exit |
|---|---|---|
| `at demo.b.b(SourceFile:1)` | `at demo.Worker.parse(Worker.java:10)`, then `at demo.Worker.load(Worker.java:5)` | 0 |
| `at demo.Main.main(SourceFile:5)` | four frames: `Math1.inner`, `Math1.middle`, `Math1.outer`, `Main.main`, with file and line | 0 |
| `demo.a: run failed`, `Caused by: …`, `... 1 more` | exception classes renamed, both chains retraced, `... 1 more` kept | 0 |
| `Suppressed: demo.a: s` | header **unchanged**, its frames retraced | 0 |
| logcat threadtime (`… E AndroidRuntime: `, `… W MyTag  : `) and brief (`E/AndroidRuntime( 4242): `) prefixes | prefix kept, and repeated on every added line | 0 |
| thread dump lines (`  at a.b.c(SourceFile:1)`) | retraced; `- waiting to lock <0x0> (a demo.a)` unchanged | 0 |
| an `am_crash` line of the `events` buffer | **unchanged**; a `--regex` with `%c` renames the exception class | 0 |
| `(Unknown Source)`, `(SourceFile)`, `(Native Method)`, `(Unknown Source:0)` | file without a line, and one candidate only: `at demo.Worker.load(Worker.java)` | 0 |
| ambiguous overloads (hand-written mapping) | `at …first(Foo.java)` followed by `<OR> at …second(Foo.java)` | 0 |
| class not in the mapping, framework frames, text that is not a trace, empty input | unchanged | 0 |
| unknown method or line in a mapped class | class renamed, the rest kept: `demo.Worker.zz(Worker.java:1)`, `demo.Worker.b(Worker.java:999)` | 0 |
| CRLF line ends | LF in the output | 0 |
| non-ASCII UTF-8, also with `LC_ALL=C` (Java 11, 17, 21) | preserved | 0 |
| a byte that is not UTF-8, trace given as a **file** | nothing, `MalformedInputException` | 1 |
| the same trace on **stdin** | the byte replaced by U+FFFD | 0 |

Several traces in one input gave the same output as one call each.

*Mapping input*

| Mapping | Result | Exit |
|---|---|---|
| missing path | `Error: Could not find mapping file '…'.` | 1 |
| random text, binary data, a directory, no read permission, cut in the middle of a member line | `InvalidMappingFileException: Unable to parse mapping file` | 1 |
| empty file, comment header only, unrelated mapping | input unchanged, **nothing on stderr** | 0 |
| cut after a class header, or with a broken member line added | retraced in part or in full, no warning | 0 |
| a class header with `=>` for `->` | retraced in part, warning on stderr | 0 |
| map version `99.0` | retraced, warning `Map version '99.0' is unknown or introduced later than …` | 0 |
| map version `1.0`, or no comment header | retraced, no warning | 0 |

A mapping written by R8 9.6.1 (map version 2.2) gave identical output with every R8 version in the table above, 8.2.2 included.

*Mapping of another build.* The two builds produced identical obfuscated traces. With the second mapping, the first build's `at demo.b.b(SourceFile:1)` became `at demo.Worker.decode(Worker.java:50)` and `at demo.Worker.load(Worker.java:45)` instead of `parse`, line 10, and `load`, line 5: exit 0, nothing on stderr, also with `--verbose`. Nothing in the exit code or the output shows it. The map id does:

| R8 that built the app | `# pg_map_id:` in the mapping | `"pg-map-id"` in the `~~R8{…}` marker of `classes.dex` | Source file in the DEX when the rules neither keep nor rename `SourceFile` |
|---|---|---|---|
| 8.2.2, 8.6.2, 8.10.9 | 7 hex characters | equal | `SourceFile` |
| 9.0.3, 9.6.1 | 64 hex characters | equal | `r8-map-id-<map id>` |

`retrace` 9.6.0-alpha15 ignores an `r8-map-id-` source file that does not match the mapping.

*Cost* (Java 21, launcher, a new JVM per call, warm page cache, median of 15 runs after a discarded one; synthetic mappings, plus a 31 MB one that R8 wrote for a large public jar)

| Mapping | One trace of about 25 frames | Same, limited to 2 CPUs | Same, 1 CPU | Peak RSS |
|---|---|---|---|---|
| 100 KB, synthetic | 0.23 s | 0.27 s | 0.41 s | 85 MiB |
| 5 MB, synthetic | 0.29 s | 0.37 s | 0.58 s | 109 MiB |
| 31 MB, written by R8 | 0.40 s | 0.51 s | 0.86 s | 160 MiB |
| 50 MB, synthetic | 0.48 s | 0.67 s | 1.12 s | 236 MiB |

- 100 traces in one call took 0.73 s, 0.46 s and 0.64 s with the 100 KB, 5 MB and 50 MB mappings; a 1,024-frame trace took 0.58 s with the 50 MB one.
- `--version` takes 0.10 s. The 50 MB case also ran with `-Xmx128m`. Java 17 and a direct `java -cp` call gave times of the same order.
- Nothing is printed before stdin ends, so a process cannot be kept warm between crashes.
- Two emulators of other work were running (load average 5 to 12): read the figures as indicative.

**Impact on M2-4 (`doctor`) and M6-2 (retrace handler)**
- M6-2 can run **one process per crash**, after deduplication, with a 30 s timeout (no run of a single trace took more than 1.3 s).
- Pass the trace on stdin with `--quiet` and no other option, decoded and re-encoded as UTF-8 with replacement.
- Exit code 0 is not proof of deobfuscation. Keep the original trace next to the retraced one and record what `retrace` wrote on stderr.
- Before the session, check the mapping with `--verify-mapping-file-hash`, and compare its `pg_map_id` with the `pg-map-id` of the APK's `classes.dex`; warn or refuse when they differ, and say "not verified" when either is missing.
- A crash known only from `am_crash` keeps an obfuscated exception class unless it is retraced with a `--regex`. Whatever parses the output has to accept added lines, `<OR>` alternatives and frames without a line.
- If `bundletool` is ever added ([ADR-0009](adr/0009-package-formats.md)), the same Java check covers it; `bundletool version` is no check, since it passes on Java 8.

*Not tested:* traces of a device or emulator, an APK and mapping built by the Android Gradle Plugin (and what its default rules do with `SourceFile`), multidex, ProGuard mappings, outlined or synthesized frames, partition mappings (`--partition-map`), the launchers of cmdline-tools before 24.0 (their Java requirement and R8 version), an installed `cmdline-tools/latest`, JDK 12 to 16, `build-apks` output installed on a device, cold disk cache, other operating systems.

Throwaway scripts, mappings, traces and raw outputs are in `~/bombarda-spikes/s-10/` (not committed).

**Minimum Java version: 17.** It is what the official launcher enforces; the R8 jar and bundletool alone would run on 11.

**Check command for `doctor`:** `<retrace> --version`, with the environment inherited and a 30 s timeout.
- `<retrace>` is the first of: `$ANDROID_HOME/cmdline-tools/latest/bin/retrace` (`$ANDROID_SDK_ROOT` if `ANDROID_HOME` is not set), the same path under the highest `cmdline-tools/<version>/`, then `retrace` on `PATH`.
- It passes when the exit code is 0 and the first line of stdout matches `^Retrace (\S+)`; the group is the version. On failure, show stdout and stderr together.

**Recommendation for M2-4**
- Check Java first, once for every tool that needs it, resolving it as the launcher does: `$JAVA_HOME/bin/java` if `JAVA_HOME` is not empty, otherwise `java` on `PATH`. Run `<java> -version`, read stderr with `version "(\d+)(?:\.(\d+))?` (the major version is the second number when the first is 1) and require 17 or later.
- Then run the check command above. Without a launcher, try `<java> -cp <sdk>/build-tools/<highest version>/lib/d8.jar com.android.tools.r8.retrace.Retrace --version` and report a warning that names the fallback.
- If both fail, tell the user to install "Android SDK Command-line Tools (latest)" from the SDK Manager. Only `--mapping` needs it, so a missing `retrace` need not fail the other checks.
