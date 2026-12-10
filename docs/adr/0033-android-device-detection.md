# ADR-0033 — Android device detection rules and the adb server

- **Status:** Accepted
- **Date:** 2026-12-10
- **Originating open decision:** D-31

## Context
`DeviceDriver.list_devices` returns a `DeviceInfo` per device ([domain model §3.1](../06-domain-model.md#31-device-and-application)). The model names `kind`, `link` and `rooted` but not how the Android adapter finds them out, and what the application does with them depends on the answer: network chaos must not cut the channel that controls the device (R-03).

[ADR-0031](0031-runtime-dependency-licenses.md) requires that Bombarda never runs the `adb` binary embedded in the `adbutils` wheel. `adbutils` resolves its binary with `adb_path()`: `$ADBUTILS_ADB_PATH`, else an `adb` on `PATH` that answers `adb version`, else the embedded one. `adbutils` 2.12.0 reaches it from:

| Call site | Runs | Reached by |
|---|---|---|
| `AdbConnection._safe_connect` | `adb start-server`, when the server cannot be reached | every operation over the server socket: device list, shell, server version |
| `BaseDevice.adb_output` | any `adb` command | not used by Bombarda |
| `screenrecord` (scrcpy recorder) | passes the path to `scrcpy` | not used by Bombarda |
| `python -m adbutils` | prints the path | not used by Bombarda |

So using only the socket protocol is not enough: the first call site is part of it.

## Options considered
For the embedded binary:

1. **Check that the server answers, then use `adbutils` as it is** — no dependency on its internals, but a server that stops between the check and a later call is restarted through `adb_path()`, which can run the embedded binary.
2. **Set `$ADBUTILS_ADB_PATH` to the system `adb`** — process-wide mutable state ([ADR-0012](0012-single-device-per-session.md)), and `adbutils` still decides when to start a server.
3. **Connections that never start a server, and Bombarda starts it** — a subclass of the `adbutils` client whose connections only connect. `adb_path()` is unreachable whatever happens to the server. It overrides one private method of `adbutils`.

For `rooted`:

1. **The shell user is uid 0, or `su` is on the shell `PATH`** — read-only and silent.
2. **Run `su` to see whether it grants root** — exact, but on a rooted phone it opens a prompt on the screen and can block until someone answers.

## Decision
The Android adapter reads the properties of each ready device and one root probe, derives `DeviceInfo` from them with the rules below, and never lets `adbutils` start the adb server (option 3) or runs `su` (option 1).

**Which devices are listed.** Only the ones the server reports in state `device`. `unauthorized`, `offline`, `recovery` and every other state are skipped. A device that disappears while it is being read is skipped. So is a device whose answers cannot form a valid `DeviceInfo`, such as a missing or non-numeric SDK level: one broken device never fails the whole listing.

**`kind`** is `VIRTUAL` when `ro.kernel.qemu` or `ro.boot.qemu` is `1`, or `ro.hardware` is `ranchu` or `goldfish`; otherwise `PHYSICAL`.

**`link`** comes from the serial:

| Serial | Link |
|---|---|
| `emulator-<port>` | `LOCAL` |
| `<host>:<port>` with a loopback host (`localhost`, `127.0.0.0/8`, `::1`) | `LOCAL` |
| `<host>:<port>` with any other host | `NETWORK` |
| mDNS service name (`<name>._adb-tls-connect._tcp` for wireless debugging, `<name>._adb._tcp`) | `NETWORK` |
| anything else | `USB` |

**`rooted`** means that the shell can be or become root: `id -u` prints `0`, or `command -v su` finds an `su` binary. `su` is never executed and `adb root` is never run.

**Other fields.** `os_api_level` is `ro.build.version.sdk`; `model` is `ro.product.model`, else `ro.product.device`; `abis` is `ro.product.cpu.abilist`, else `ro.product.cpu.abi` and `ro.product.cpu.abi2`, in order, without empty values or repetitions.

**adb server.** Before listing, the driver checks that the server answers on its socket. If it does not, and its address is on this host, the driver starts it with the `adb` found on `PATH` (`adb start-server`). Without a working one, or when the server is on another host, the operation fails with a `PortError` that says to install the Android platform-tools or run `bombarda doctor`. `$ADBUTILS_ADB_PATH` has no effect. `ANDROID_ADB_SERVER_HOST` and `ANDROID_ADB_SERVER_PORT` select the server, as in `adbutils`.

**Errors.** A call that targets a device raises `DeviceUnavailable` when it fails, since the device is unknown, offline, gone or too slow; a server that cannot be reached is a `PortError`. Listing raises `DeviceUnavailable` on a timeout and `PortError` otherwise.

**Verification.** The rules are covered by unit tests with hand-written `getprop` output and a fake transport, and the transport by tests against a fake adb server that fail if `adb_path()` is reached. On real devices the opt-in module `tests/contracts/test_android_device_driver.py` runs the `DeviceDriver` contract (CONTRIBUTING.md, section 7). The pull request that changes these rules records the manual check on a physical device and an emulator.

## Consequences
- The transport overrides `AdbConnection._safe_connect`, which is private. `adbutils` is pinned below 3, and the transport tests fail if an update reaches `adb_path()` again.
- A new use of `adbutils` must be checked against the call sites above.
- `rooted` can be wrong both ways. Hidden root (such as a root manager that hides `su` from the shell) reads as not rooted; a `userdebug` image that ships `su` reads as rooted although `adbd` runs as `shell`.
- A virtual device that sets none of the three properties reads as `PHYSICAL`.
- `link` is the first hop only. A device behind a forwarded loopback port, such as an SSH tunnel, reads as `LOCAL`, and with a remote adb server the links are relative to that server. This matters to the network vectors (R-03, S-05).
- Skipped devices are invisible to the caller. Reporting `unauthorized` and `offline` devices in `list` and `doctor` needs more than the current port, and is left to those tasks.
- No `getprop` golden sample is committed yet ([ADR-0019](0019-testing-strategy.md)): they are added once reviewed for personal data.
