# ADR-0038 — `list`, the emulator start and signals in the command line

- **Status:** Accepted
- **Amended by:** ADR-0042, ADR-0043 (i: the interactive choice does not reuse the listing), ADR-0055 (h: applies to `doctor` again), ADR-0058 (h: later signals reach the session of `run`)
- **Date:** 2026-12-11
- **Originating open decision:** D-36

## Context
Backlog task M2-13 wires `bombarda list` and the automatic start of an emulator ([ADR-0035](0035-emulator-autostart.md)) into the composition root ([ADR-0036](0036-composition-root-and-platform-factory.md)). Several points are not decided:

- ADR-0035 says when a session starts an emulator, not whether `list` does.
- §3.B of the specification gives `--device` the default "first available device", and the device selection follows it. [ADR-0012](0012-single-device-per-session.md) says that with several devices and no `--device` Bombarda asks, or fails in `--ci` mode. They contradict each other.
- ADR-0035 expects an `[emulator] avd` configuration key.
- The emulator runs in a session of its own, so an unhandled `SIGTERM` or `SIGHUP` leaves it running, and [ADR-0024](0024-session-end-rules-and-exit-codes.md) asks for exit code `128 + n`.

Two behaviours were checked with Typer 0.29.3 and Python 3.13. Typer turns a `KeyboardInterrupt` into a silent exit `130`, not into Click's `Aborted!` and `1`. Under `asyncio.run` the first Ctrl+C cancels the main task, and a second one raises in the middle of the teardown and abandons it.

## Options considered
1. **Does `list` start an emulator?** (a) No; (b) yes, as a session does. A started emulator is read-only and thrown away, so it holds only the apps of the AVD, usually none: (b) takes 12 to 20 seconds to say nothing.
2. **Several devices, no `--device`:** (a) fail and list the serials; (b) keep taking the first. (b) runs a destructive test on a device the user did not name.
3. **The AVD of the configuration file:** (a) a settings value given to the factory constructor; (b) a parameter of `emulator_launcher()`. (b) puts a setting of one adapter in the signature that every consumer calls.
4. **Rendering of `list`:** (a) plain aligned text; (b) Rich tables, with `rich` as a direct dependency. (b) has to be told not to wrap, truncate or read markup in text that apps choose.
5. **Signals:** (a) one handler of Bombarda for `SIGINT`, `SIGTERM` and `SIGHUP`; (b) the `SIGINT` handling of `asyncio` and handlers for the other two. With (b) a second Ctrl+C leaves an emulator running.

## Decision
`list` only reports what is connected, a session takes the one ready device or starts an emulator, and every command that runs asynchronous work stops cleanly on the three signals (options 1a, 2a, 3a, 4a and 5a).

**a. `list`.** It never starts an emulator and takes no flag. With no ready device it says so in one line and exits `0`: an empty answer is an answer. The devices that adb reports as `unauthorized` or `offline` show as warnings on standard error.

**b. Factory.** `PlatformFactory` gains `emulator_launcher()`, which, like the driver, is built on the first call, returns the same instance afterwards and does no I/O. The Android factory gives both one adb transport.

**c. Several devices.** With several ready devices and no `--device`, the session fails with one line that lists the serials and says to pass `--device`, and exits `2`. The error is `DeviceUnavailable`. The interactive choice of M2-5 goes in front of it.

**d. Choice of the AVD.** The configuration file gains `avd` in an `[emulator]` table, a string that is not blank. The order is `BOMBARDA_AVD` when set and not empty, then the file, then the only AVD there is. A name that no AVD has is an error that says where the name came from. The value reaches the adapter as `PlatformSettings(virtual_device=...)`, given to the factory constructor, so the mapping of ADR-0036 becomes `Callable[[PlatformSettings], PlatformFactory]`. The type is in `bombarda.infrastructure.platforms`: the core never reads it, the composition root and the factories may import it, and `infrastructure` can import neither `cli` nor `config`. There is no new flag, and `list`, which starts nothing, does not read the file.

**e. Output of `list`.** Plain text on standard output, with no colors, no animations and no new dependency: for each device a heading with serial, model, API level, physical or virtual and the link, then one app on each line, the package name first, then version name and version code. Nothing is wrapped or truncated. Text from the device is escaped so that it stays on its line. A device whose apps cannot be read gets an error on standard error, the others are still listed, and the exit code is `2`.

**f. Logging.** `cli.py` configures logging once for a command: warnings and errors from anywhere and the informational messages of Bombarda, one line each on standard error, without tracebacks. The informational messages are what tells the user why `run` waits for an emulator. There is no `--verbose`.

**g. `run` until M3-8.** After the summary it acquires the device with `session_device`, says which one and whether Bombarda started it, releases it, which stops a started emulator, and exits `2` as not implemented.

**h. Signals.** For the duration of a command's asynchronous work, `cli.py` handles `SIGINT`, `SIGTERM` and `SIGHUP` itself. The first one cancels the work, the teardown runs, and the process exits `128 + n`: 130, 143, 129. Later ones are ignored, so that the bounded stop of ADR-0035 g can finish. A signal wins over an error and over the result of the work. A signal that was ignored when the process started stays ignored, so `nohup` keeps working. Output that can no longer be written, as after the terminal is closed, is discarded: otherwise Python would exit 120 when its last flush fails.

**i. Placement.** The listing of devices and apps is a use case in `bombarda.application`, which M2-5 reuses; `cli.py` only renders it.

## Consequences
- **Deviates from specification §3.B:** `--device` no longer defaults to the first of several devices. One phone connected by both USB and Wi-Fi counts as two and needs `--device`.
- `DeviceUnavailable` also means that no single device could be chosen. M2-5 may need a type of its own.
- A script that wants a device to exist has to read the output of `list`: its exit code is `0` with no device too.
- Until M3-8, `bombarda` with no device boots and stops an emulator, about 15 to 25 seconds, only to exit `2`.
- With `-p` on a started emulator the app is there only if the AVD has it (ADR-0035). That check is not made here.
- A stop that hangs cannot be hurried with a second Ctrl+C. It is bounded, a little over a minute at worst. `SIGKILL` still works and leaves the read-only emulator running.
- A first signal that arrives while an emulator is already being stopped cuts the polite stop short and kills the process.
- A signal received outside the asynchronous work, while no emulator exists, keeps its default effect.
- An emulator that fails to boot is still reported with the last lines of its log (ADR-0035 h), more than one line.
- `list` has no styling. Rich arrives with the terminal dashboard.
- Unexpected exceptions still exit `1` until M6-7.
