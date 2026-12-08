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
