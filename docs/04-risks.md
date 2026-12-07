# Risk Register

> L = likelihood, I = impact (High/Medium/Low). Review at the close of every milestone.

| ID | Risk | L | I | Mitigation | Spike/Decision |
|---|---|---|---|---|---|
| R-01 | On non-root devices many crash sources (tombstones, ANR traces) are inaccessible → missed crashes | H | H | Combine multiple sources (logcat crash buffer, dropbox, exit-info); document the limits | S-03 |
| R-02 | `--polite` not feasible as described due to certificate pinning / untrusted user CAs | H | M | Connection-level rate-limiting without TLS inspection, or scale down the requirement | S-06 |
| R-03 | Cutting the network with adb over Wi-Fi interrupts device control | H | H | Detect the adb transport and disable the vector; prefer USB in `--maxima` | S-05 |
| R-04 | Poor UI tree on Flutter / games / canvas → the LLM "navigates blind" | M | H | Fallback to screenshot + vision model; coordinate-based random exploration | S-07, D-15 |
| R-05 | Small local models produce invalid actions or loops | M | M | Validated structured output, limited retries, `state_hasher` anti-loop, fallback to deterministic chaos | S-09 |
| R-06 | High API costs in 30-minute `--maxima` sessions | M | M | Configurable token budget, on-screen cost estimate, aggressive pruning, LLM only in navigation phases | — |
| R-07 | Damage to the user's physical device (deleted data, overheating, changed settings) | M | H | `--wipe` off by default, temperature monitor, restore settings (network, rotation, permissions) in `TEARDOWN` even on error | — |
| R-08 | Anomalous traffic toward third-party backends (misuse / unintentional DoS) | M | H | Disclaimer, `--polite`, warning when the app is not installed from a local `--apk` | S-06 |
| R-09 | Flaky e2e tests (slow devices, system popups) | H | M | Deterministic target app, emulator with snapshots in CI, `navigation_trap` skill | S-08 |
| R-10 | Over-engineering: too many patterns before delivering end-to-end value | M | M | Vertical slices (see plan §1), ports introduced only when needed | — |
| R-11 | Personal data sent to cloud LLMs | M | H | Redaction by default, explicit warning, preference for local models | D-10 |
| R-12 | API breakage in young libraries (uiautomator2, LiteLLM) | M | L | Pinned versions, thin adapters behind ports | — |
