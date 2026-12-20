# ADR-0042 — Devices that are not ready, the adb server port and one `aapt2` lookup

- **Status:** Accepted
- **Amended by:** ADR-0044, ADR-0055 (d: `doctor` handles the three signals)
- **Date:** 2026-12-11
- **Originating open decision:** D-40

## Context
Backlog task M2-14 closes what Milestone 2 left open before its exit tests:

- `list` names a device that is not ready only in a warning on standard error, which [ADR-0038](0038-list-emulator-start-and-signals.md) a asks for `unauthorized` and `offline`. `HostDiagnostics` ([ADR-0039](0039-doctor-checks-and-exit-code.md)) can give every one of them.
- A value of `ANDROID_ADB_SERVER_PORT` that is not a port ends `run` and `list` with a traceback when it is a number out of range, and with a message about `adbutils` when it is not a number.
- `DeviceDriver` reads the state of a device without permissions as `no`: `adbutils` splits its device list on any white space.
- `doctor` and the install path look for `aapt2` with two functions that differ: only the install one goes on to `ANDROID_SDK_ROOT` when `ANDROID_HOME` has no `aapt2`, and only the `doctor` one reads `-alpha` and `-beta` folders. Both ask for the same thing of the file, a regular and executable one.
- ADR-0038 h says that every command that runs asynchronous work handles SIGINT, SIGTERM and SIGHUP itself. `doctor` follows ADR-0039 instead.

## Options considered
1. **Not-ready devices in `list`:** (a) part of its answer, on standard output; (b) better warnings only. (b) leaves what is connected on standard error, where it is easy to miss.
2. **A blank port:** (a) an error; (b) unset, as an empty `BOMBARDA_MODEL` is ([ADR-0032](0032-cli-flag-validation.md), rule 13). `adbutils` fails on a blank value when it is imported, so (b) would mean changing the environment of the process.
3. **The `aapt2` lookup:** (a) one function for both; (b) two, aligned. (b) can drift again.
4. **Signals of `doctor`:** (a) correct ADR-0038; (b) give `doctor` the handler. `doctor` has nothing to tear down.
5. **The state of a device:** (a) parse the answer of the server whole, as `doctor` does; (b) widen `DeviceDriver` so that it returns every device, against [ADR-0033](0033-android-device-detection.md).

## Decision
`list` reports every device the adb server knows, and one rule each decides the server port, the state of a device and the `aapt2` to use (options 1a, 2a, 3a, 4a and 5a).

**a. `list`.** After the ready devices and their apps, one line for each device that is not ready: serial, state and what to do about it. They are part of the answer, on standard output, and the exit code stays `0` when nothing else failed. The warning of the driver for the same device is not shown by `list`. A use case in `bombarda.application` returns both kinds of device, so that M2-5 can reuse them; `DeviceDriver` is unchanged and the second kind comes from `HostDiagnostics`. If that second question to the server fails, one warning says so and the ready devices are listed.

| State | What to do |
|---|---|
| `unauthorized` | accept the USB debugging prompt on the device |
| `offline` | reconnect it, or restart adb yourself |
| `no permissions` | add a udev rule for it, see `bombarda doctor` |
| any other | check `adb devices` |

**b. Server port.** `ANDROID_ADB_SERVER_PORT` is unset or a number from 1 to 65535. One function says whether it is; a blank value is not a port. `run` and `list` print one line that names the variable and the range and exit `2`, before any device contact. `doctor` keeps reporting it as the error of its `adb server` line and exits `2`: diagnosing is its job, so it is not a usage error.

**c. `aapt2`.** One lookup, used by `doctor` and by the install: the newest build-tools that has an executable `aapt2` under `ANDROID_HOME`, then under `ANDROID_SDK_ROOT`, then `aapt2` on `PATH`. Versions are compared as in ADR-0039, previews included.

**d. Signals.** ADR-0038 h applies to `run` and `list`. `doctor` follows ADR-0039: Ctrl+C exits `130` without a traceback, and SIGTERM and SIGHUP keep their default action.

**e. State of a device.** The driver reads the same `host:devices` answer as `doctor`, with the same parser, which keeps the state whole. The request still goes over the `adbutils` connection of `transport/`: no `adb` process is added and the embedded binary is never run ([ADR-0031](0031-runtime-dependency-licenses.md)). A state that starts with `no permissions` is called that, without the explanation adb adds. The warning of the driver gives the state and what to do.

## Consequences
- **Amends ADR-0038:** decision a, since a device that is not ready is now a line of `list` on standard output and no longer a warning; decision h, which covers `list` and `run` and not `doctor`. The rest of ADR-0038 stands.
- **Amends ADR-0039:** decision c, since `doctor` now goes on to `ANDROID_SDK_ROOT` when `ANDROID_HOME` has no `aapt2`.
- ADR-0033 is unchanged: which devices are ready, what is read from each and how the server is reached stay as they are.
- A blank port is refused, although `adb` itself ignores an empty variable. This departs from the rule of Bombarda for its own variables.
- **A preview `aapt2` can be chosen over a stable one:** with `36.1.0` and `37.0.0-rc1` installed, both `doctor` and the install take the second. The install used to read `-rc` folders and no `-alpha` or `-beta` ones.
- `doctor` shows the path of the `aapt2` the install runs, as long as both see the same environment.
- `list` asks the server for its devices twice. A device that changes state between the two can show in both parts or in neither.
- `list` shows no line for a device in state `device` that could not be described: the warning of the driver still does.
- `doctor` keeps advice of its own for each state, longer than the one of `list`.
