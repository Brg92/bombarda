# ADR-0023 — `--polite` as best-effort traffic pacing

- **Status:** Accepted
- **Date:** 2026-12-08
- **Originating open decision:** D-19

## Context
Specification §8 requires a built-in rate-limiting mechanism (`--polite`) so that `--maxima` sessions do not cause anomalous traffic or outages on the target app's backends. Spike S-06 (see [05-spikes.md](../05-spikes.md)) measured what is achievable on a non-root device without TLS inspection:
- a CONNECT proxy can pace **new connections** per host, but connection reuse and HTTP/2 make a **request** limit ineffective;
- clients that ignore the system proxy (raw sockets, `Proxy.NO_PROXY`) bypass it, and `HttpURLConnection` connects directly when the proxy refuses or delays too long;
- the emulator option `-http-proxy` routes all TCP traffic of the emulator through the proxy without touching device settings;
- `settings delete global http_proxy` does not remove the proxy; `http_proxy :0` does, and a proxy left behind by a crashed run persists across reboots.

## Options considered
1. **Best effort, stated as such** — delay-only proxy, full TCP coverage on emulators started by Bombarda, pacing of Bombarda's own actions, safe teardown and repair. The most that is achievable; more complex, and it changes device settings on physical devices.
2. **Pace Bombarda's own actions only** — simple, no device settings changed, but traffic the app generates by itself (retries, background requests) is not limited.
3. **Drop `--polite` from v0.1** — leaves only the disclaimer, against a requirement the specification treats as ethical.

## Decision
`--polite` is best-effort traffic pacing: it delays, and never refuses, new connections per host through a local CONNECT proxy, paces Bombarda's own actions, and warns clearly about what it does not cover.

- **Emulators started by Bombarda** (M2-7): the emulator is launched with `-http-proxy`, which covers all its TCP traffic. With `-http-proxy` the proxy sees IP addresses, not host names (spike S-06), so pacing there is per IP address: a backend served from several addresses or a CDN is paced less precisely.
- **Physical devices and emulators already running:** the system proxy is set to the local proxy through `adb reverse`; only clients that honor the system proxy are covered.
- **Never refuse:** the limiter only delays, with a delay short enough that clients do not fall back to direct connections.
- **Teardown:** the previous proxy value is saved before the change and restored at the end; if there was none, `http_proxy` is set to `:0` and the related keys are deleted. A marker records that a proxy was set, so the next run or `bombarda doctor` can repair a device left behind by a crashed run.

## Consequences
- **Deviation from the specification:** §8 promises a protection; v0.1 delivers best-effort pacing, and the CLI warning, README and disclaimer say so explicitly (not covered: request rate on reused or HTTP/2 connections, clients that bypass the system proxy, UDP and QUIC).
- The disclaimer sentence "its exact behavior depends on spike S-06" is replaced with a reference to this ADR (M0-7).
- Delays reach the app as latency and timeouts and can change what a session finds; reports state whether `--polite` was active.
- A proxy that returns errors is not a reliable network cut (input for spike S-05 in M4).
- Pacing Bombarda's own actions was not measured in S-06 and is validated when `--polite` is implemented (M7).
