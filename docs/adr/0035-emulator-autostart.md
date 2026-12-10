# ADR-0035 — Automatic start of a headless emulator

- **Status:** Accepted
- **Date:** 2026-12-10
- **Originating open decision:** D-33

## Context
§2.B of the specification asks for the "automatic start of the Android emulator (Headless / KVM) if no physical device is present". It does not say which emulator, with which options, when it counts as ready, or who stops it. The backlog (M2-7) words the condition as "if no device".

Behaviour measured on one machine: emulator 37.3.10, system image `android-36.1` `google_apis_playstore` x86_64, KVM available.

| Question | Observed |
|---|---|
| Boot with `-no-window -no-audio -no-boot-anim -read-only` | adb reports `device` after about 9 s, `sys.boot_completed` is `1` after about 12 s (`-gpu software`) or 19 s (`-gpu swiftshader`); `dev.bootcomplete` changes at the same time and the package manager answers by then. A second start takes as long as the first |
| `-gpu auto` | falls back to software rendering on this host |
| No usable `/dev/kvm`, or `-accel off` | the emulator exits with status 1 at once: x86_64 emulation requires hardware acceleration |
| Console or adb port of `-port` held by another process, including another emulator | **no error and no exit**: the emulator keeps running without that port. `emulator-<port>` is then the other emulator, or, when only the console port is taken, an adb connection to the new one and a console that belongs to somebody else |
| Two instances of one AVD with `-read-only` | both boot |
| Quickboot snapshot saved by an ordinary run of the AVD | does not load with software rendering; one `-read-only` boot that tried gave three disk images a new modification time (same size, content not compared) |
| AVD folder after runs with `-read-only -no-snapshot` | every disk image and the snapshot are byte for byte unchanged; the emulator still rewrites small files of its own (launch parameters, modem state, `initrd`, `tmpAdbCmds/`) and removes `bootcompleted.ini` |
| `emu kill`, SIGTERM | exit status 0 after about 1 s; adb may list the serial as `offline` for a moment |
| The process that started it receives SIGKILL during the boot | the emulator keeps running, completes its boot and stays until stopped by hand |

## Options considered
**When to start one.** (a) When no physical device is present, the wording of the specification: starts an emulator next to one that already runs, which wastes memory and CPU, and [ADR-0012](0012-single-device-per-session.md) already chooses among several devices. (b) When no device at all is ready.

**Which AVD.** (a) A `--avd` flag: extends the flags of specification §3.B. (b) A configuration key: the configuration is loaded by M2-12. (c) An environment variable, with the only AVD as the default.

**Telling that the started process is the emulator behind the serial.** (a) Trust the port chosen before the launch: two sessions, or an emulator started by hand in between, make Bombarda use and then shut down an emulator it did not start. (b) Mark the guest with a boot property and read it back: says nothing about the console port that receives `emu kill`. (c) Check on the host that the process Bombarda started listens on both ports.

**Knowing that the boot is over.** (a) Watch `logcat` for the boot broadcast. (b) Ask for `sys.boot_completed` at an interval.

## Decision
Bombarda starts an existing AVD headless and read-only only when no device is ready and none was asked for, trusts it only while its own process holds its ports, and stops what it started and nothing else.

**a. When.** An emulator is started only if `DeviceDriver.list_devices` returns nothing and no `--device` was given. A running emulator is a device. A `--device` that is not listed is an error, never a reason to start one. Devices that adb reports as `unauthorized`, `offline` or in any state other than `device` do not count ([ADR-0033](0033-android-device-detection.md) skips them); the driver now logs a warning for each, so that an emulator starting while a phone waits for authorization is not a surprise. The rule is `bombarda.application.session_device`.

**b. Which AVD.** `BOMBARDA_AVD` when it is set and not empty, which must name an AVD of `emulator -list-avds`; else the only AVD there is. With none, or several and no variable, the start fails with one line that says to create one, or lists the names. Bombarda never creates, edits or deletes an AVD.

**c. Which binary.** `$ANDROID_HOME/emulator/emulator`, then `$ANDROID_SDK_ROOT/emulator/emulator`, then `emulator` on `PATH`, the first that exists and is executable. An `emulator` on `PATH` that resolves into a `tools` directory is the launcher of old SDKs and is not used.

**d. Acceleration.** `/dev/kvm` must exist and be readable and writable; the message says which of the two is wrong. The emulator would fail by itself, but its message does not say how to fix it.

**e. Options.** `-avd <name> -no-window -no-audio -no-boot-anim -read-only -no-snapshot -gpu software -port <port>`. Software rendering needs neither a display nor a working GPU driver, and was the faster of the two software modes. `-no-snapshot` boots afresh. It was added because, once another emulator (an ordinary run of the same AVD) had saved a quickboot snapshot, a `-read-only` boot went to load it and changed the modification time of three disk images; their contents were not compared on that run. A later boot with the same options failed to load that snapshot under software rendering and left the images as they were, so the link with the snapshot is an inference. With `-no-snapshot`, every disk image stayed byte for byte unchanged. A quickboot snapshot also holds whatever was last left running, and a cold boot takes seconds. Post-login snapshots are the subject of spike S-08. The launcher accepts further options, which is where `-http-proxy` of [ADR-0023](0023-polite-best-effort.md) goes.

The port is the lowest even one from 5554 to 5682 that, with the next one, nothing listens on and that adb does not list, so the serial `emulator-<port>` is known in advance.

**f. Boot.** The adb server is checked and started as in ADR-0033, and must be on this host. The emulator has booted when its process listens on `127.0.0.1` on both ports (read from `/proc`), adb reports the serial as `device`, and `sys.boot_completed` is `1`. adb has no event for the end of the boot, so it is asked every second, for at most 180 seconds. If another process listens on one of the ports, the instance is stopped and the next port is tried, three launches at most. If the process exits, the start fails at once with its status and the last lines of its output; on a timeout the emulator is stopped first.

**g. Ownership and stop.** Bombarda owns the process it started. It is stopped when the session ends and on every failure or cancellation after the launch: `adb emu kill` with the `adb` of the system, only while the process listens on its console port, then 30 seconds of grace (the emulator allows itself 20), then SIGTERM, then SIGKILL. Only that process is signalled: helpers it starts, such as `netsimd`, are shared between emulators and exit by themselves. It runs in a session of its own, so that a Ctrl+C in the terminal reaches Bombarda and not the emulator, and the session can finish its work on the device before stopping it.

**h. Output and errors.** The output of the emulator goes to a file in a temporary directory, never to the terminal. The directory is removed on stop and kept when the start fails, and the error names it and quotes its last lines. A start that cannot happen raises `PortError`, an emulator that does not become ready `DeviceUnavailable`; the command line turns both into exit code `2` ([ADR-0024](0024-session-end-rules-and-exit-codes.md)).

**Structure.** The port is `EmulatorLauncher`, whose `start` returns a `RunningEmulator` handle. `AndroidEmulatorLauncher` holds the rules; `transport/emulator.py` only starts processes and reads the host. A new import contract, `subprocess-in-transport`, keeps `subprocess` out of everything else.

## Consequences
- `bombarda` can work with no device attached, on a Linux host with KVM, an SDK and an AVD.
- Whatever a session installs or changes in the emulator is lost when it stops. This matters to `-p` mode, which expects an app that is already installed: on a started emulator it is there only if the AVD itself has it.
- The ownership check reads `/proc/net/tcp` and the descriptors of the child, so it is Linux only, like Bombarda. An emulator that listened only on IPv6, or from another process than the one started, would never pass it and the start would time out.
- SIGKILL leaves a read-only instance running: nothing can intercept it. It is harmless, but it uses memory and its log directory stays in the temporary directory until it is stopped by hand, and the next session uses it as an ordinary device. `doctor` could report such instances (M2-4).
- SIGTERM and SIGHUP, unhandled, leave it running too. The task that wires the emulator start into the composition root (M2-13) must stop an emulator Bombarda started on both, as already happens on Ctrl+C, and exit with 128 plus the signal number like it ([ADR-0024](0024-session-end-rules-and-exit-codes.md): 129 and 143, 130 for Ctrl+C).
- `doctor` should report a missing emulator binary and an unusable `/dev/kvm` before a session needs them (M2-4).
- An `[emulator] avd` configuration key can be added once the configuration is loaded (M2-13); `BOMBARDA_AVD` would override it.
- The measurements are from one machine and one image. Slow hosts or the first boot of a new AVD may need a longer timeout, which is a parameter of the launcher but not yet a setting.
