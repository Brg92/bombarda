# ADR-0039 — Checks of `doctor` and its exit code

- **Status:** Accepted
- **Amended by:** ADR-0042, ADR-0044, ADR-0055 (exit code: SIGTERM and SIGHUP are handled)
- **Date:** 2026-12-11
- **Originating open decision:** D-37

## Context
§3.C of the specification says that `bombarda doctor` "checks that `adb`, `aapt2`, `retrace`, USB permissions (`udev`) and the configured LLM endpoint respond correctly", and §5 names a `DoctorCheckUseCase`. Later decisions add checks: the LLM model ([ADR-0018](0018-no-default-llm.md)), Java and where to find `retrace` ([spike S-10](../05-spikes.md#s-10--retrace)), the emulator binary, `/dev/kvm` and emulators left running ([ADR-0035](0035-emulator-autostart.md)), and the devices that are not ready, which `DeviceDriver.list_devices` leaves out by design ([ADR-0033](0033-android-device-detection.md)). Neither document says which failures stop a command, what `doctor` may contact, or whether it may change anything.

Measured on one machine (platform-tools 37.0.3, `adbutils` 2.12.0, build-tools 36.1.0):

| Question | Observed |
|---|---|
| `adbutils` device list for a state with spaces, such as `no permissions (…)` | the line is split on any white space, so the state reads `no` |
| `aapt2 version` | prints on stderr, exit 0 |
| `adb version` with `ANDROID_ADB_SERVER_PORT` set to `99999`, `abc` or `0` | exit 1, with a message about the variable |
| The same with an empty variable | exit 0; `adbutils` fails on it |
| Command line of an emulator started by Bombarda | holds its options, never its log directory, which only its open files show |
| Parent of an emulator whose launcher was killed with SIGKILL | the user's `systemd`, a subreaper, not PID 1 |

## Options considered
**Devices that are not ready.** (a) Widen `DeviceDriver.list_devices`: every caller would have to filter, against ADR-0033. (b) A separate read-only port for what `doctor` looks at.

**A server that is not running.** (a) Start it, as every other command does (ADR-0033): `doctor` would show the devices, but change the host. (b) Only report it.

**A remote LLM endpoint.** (a) Send a request, as "responds correctly" asks: it can cost money and send data without consent. (b) Contact only this host.

**Severity.** (a) Every failed check is an error. (b) Only what stops every session is.

## Decision
`doctor` reports one line for each check, as `ok`, `warning` or `error`, changes nothing on the host or on a device, contacts no host but this one and the adb server the user configured, and exits `2` only if a line is an error.

**a. Ports.** `DeviceDriver` is unchanged. `HostDiagnostics` returns facts about the host and its devices as plain domain values, among them the state of every device as adb words it, and `LlmEndpointProbe` asks a model server on this host what it serves, without a prompt. The statuses and the advice are decided from those facts by `DoctorCheckUseCase`.

**b. Layout.** Value types in `domain/diagnostics.py`, the use case in `application/doctor.py`, the Android adapter with its parsers beside the other Android modules, the processes in `transport/`, and the HTTP probe in `infrastructure/llm/`. `PlatformFactory` gains `host_diagnostics()` ([ADR-0036](0036-composition-root-and-platform-factory.md)).

**c. Checks**, in this order:

| Line | `ok` when | `warning` | `error` |
|---|---|---|---|
| `adb` | the `adb` on `PATH` answers `adb version` | | missing, or it does not answer |
| `adb server` | it answers on its socket | not running, and on this host | `ANDROID_ADB_SERVER_PORT` is not a port; no answer from another host |
| `device`, one for each serial | state `device` | any other state, no device, or no server to ask | the server answers but cannot list them |
| `aapt2` | `aapt2 version` answers | missing, or it does not answer | |
| `java` | version 17 or later | missing, older or unreadable | |
| `retrace` | the launcher answers `--version` | only the `d8.jar` fallback works, the launcher fails, or neither exists | |
| `config` | the file is valid, or the default one is absent | | the file cannot be used |
| `model` | a model is set, and its endpoint answers or is not on this host | no model, no answer, the model is not served, or the key variable of a remote provider is not set | |
| `emulator` | the binary is found | not found | |
| `kvm` | `/dev/kvm` is readable and writable | missing or not usable | |
| `emulators` | no orphan left by Bombarda | one orphan or more | |

- **adb** is resolved as in ADR-0033. `adb version` runs without `ANDROID_ADB_SERVER_PORT`, which it checks even though it contacts no server, so that a bad value is reported once and on its own line. No minimum version is asked.
- **adb server.** `doctor` never starts it: the next command that needs it does (ADR-0033), so a server that is not running on this host stops nothing.
- **aapt2** is `build-tools/<highest version>/aapt2` of the SDK named by `ANDROID_HOME`, else `ANDROID_SDK_ROOT`, else the one on `PATH`. No code uses it yet; the task that first does decides whether it becomes required.
- **Java and retrace** follow S-10: `$JAVA_HOME/bin/java` when the variable is not empty, else `java` on `PATH`; the launcher under `cmdline-tools/latest`, then the highest `cmdline-tools/<version>`, then `retrace` on `PATH`; without a launcher, the class in `build-tools/<highest>/lib/d8.jar`.
- **Version folders** are compared as numbers; `-rc`, `-beta` and `-alpha` folders rank below their final release, and other names are skipped.
- **Emulator binary and `/dev/kvm`** are found with the rules of ADR-0035 c and d, in the code the launcher uses.
- **Emulators left running.** A `qemu-system-*` or `emulator*` process with a file open that is `emulator.log` in a `bombarda-emulator-*` directory, and whose session is gone. The emulator runs in a session of its own (ADR-0035), so its parent tells: while it is a Bombarda process (its script, or `python -m bombarda`), reached past any emulator launcher, the emulator is in use and is not reported; once that process dies the emulator is given to PID 1 or to a subreaper, and is an orphan. Its serial is the console port it listens on, and the line says how to stop it. `doctor` never stops one.

**Exit code.** `0` when no line is an error, `2` when one is ([ADR-0024](0024-session-end-rules-and-exit-codes.md)): never `1` or `3`. Ctrl+C exits `130` without a traceback; SIGTERM and SIGHUP end the process with their default action, which gives 143 and 129, since there is nothing to restore.

**d. Output.** One line for each check with the status as a word, the advice of a warning or an error indented on the next line, and a last line that counts both. Colour only when the output is a terminal and `NO_COLOR` is unset or empty. No key or credential is printed: of the environment only paths, addresses and the model name appear. `doctor` takes `--config` with rule 17 of [ADR-0032](0032-cli-flag-validation.md), so that it checks the file a session will use: a flag that breaks the rule ends the command at once, and a file with invalid content is the `config` line, after which the other checks run.

**e. LLM.** The model and the endpoint come from `BOMBARDA_MODEL`, else from the configuration file, with the endpoint tied to the model of the file ([ADR-0034](0034-configuration-file-loading.md)); the line says which. A request is sent only to a host written as `localhost`, as an address of `127.0.0.0/8` or as `::1`; no name is resolved to decide it, so another name for this machine counts as remote, as does `::ffff:127.0.0.1`. In `OLLAMA_HOST`, `0.0.0.0` is what the server listens on and is asked at `127.0.0.1`. The request is one `GET`, with no proxy, no redirect and none of the credentials or query of the URL.

| Case | Request |
|---|---|
| `ollama/` or `ollama_chat/` model | `/api/tags` of the endpoint, else of `OLLAMA_API_BASE`, else of `127.0.0.1:11434`; the model has to be listed |
| other model with an endpoint on this host | `<endpoint>/models`; `2xx`, `401` and `403` count as an answer |
| any other host, or a provider's default one | none: the line says that it was not contacted, and whether the variable of the provider's key is set; an unset one is a warning |
| no model | `/api/tags` of `OLLAMA_HOST` when it is on this host, else of `127.0.0.1:11434`; if it answers, a local model is suggested |

`LiteLLM` is not a dependency yet, so the variables are the ones its documentation names, and a real completion test belongs to M5.

**f. Bounds.** Checks run concurrently and print in the order above. A process is given 5 s, `retrace` 30 s and an HTTP request 3 s; a check that outlives its bound says that it timed out, and the others still report.

**bundletool** gets no line: no code uses it. The Java check already covers its prerequisite, and the ADR that adopts it adds a check.

## Consequences
- **Deviates from specification §3.C:** a remote LLM endpoint is not checked to "respond correctly"; an opt-in flag to test one is a possible follow-up.
- **Extends specification §3.B:** `doctor` accepts `--config`.
- **Deviates from specification §7:** the use case is in `application/doctor.py`, one module for each slice, not in `use_cases.py`.
- Rule 22 of ADR-0032 no longer applies to `doctor`.
- `doctor` exits `0` on a machine where a session could still fail, for example with no model and no `--blind`: warnings have to be read.
- `list` could use `HostDiagnostics` to show the devices that are not ready (M2-13).
- The warning that `list_devices` logs for a device without permissions still words its state as `no`, and `run` and `list` still fail with a traceback on a port out of range: both are left to fixes of their own.
- The detection of left-over emulators reads `/proc`, as the ownership check of ADR-0035 does. An emulator started through the launcher by another program, such as its contract test, is reported as an orphan while that program runs.
- A device behind a remote adb server gets the advice of a local one: udev rules and cables are those of the server's host.
