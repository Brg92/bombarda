# ADR-0055 — Signals of `doctor`

- **Status:** Accepted
- **Amended by:** ADR-0058
- **Date:** 2026-12-20
- **Originating open decision:** D-53

## Context
[ADR-0038](0038-list-emulator-start-and-signals.md) h makes every command that runs asynchronous work handle `SIGINT`, `SIGTERM` and `SIGHUP`: the first one cancels the work, the teardown runs and the command exits `128 + n` ([ADR-0024](0024-session-end-rules-and-exit-codes.md)). [ADR-0042](0042-milestone-2-hardening.md) (option 4a, decision d) and [ADR-0039](0039-doctor-checks-and-exit-code.md) left `doctor` out of it: Ctrl+C exits `130` without a traceback, and SIGTERM and SIGHUP keep their default action, "since there is nothing to restore".

That reasoning no longer holds. Since [ADR-0053](0053-how-programs-are-run-and-stopped.md) every program runs in a session of its own, so a hangup of the terminal and a SIGTERM reach Bombarda and not the program. `doctor` runs `retrace --version`, `java -version`, `adb` and `aapt2`, and when the process dies with the default action the tool it was running stays until it ends or times out, at most 30 s. ADR-0053 lists this as an open follow-up.

`doctor` calls `asyncio.run` itself. `run` and `list` go through `run_async` (`cli/signals.py`), which handles the three signals, cancels the work so that `run_blocking` ends the group of the running program, prints `Interrupted by SIG…` and exits `128 + n`.

## Options considered
a. **How:**
   1. `doctor` runs its use case through `run_async`, like `list`. One handler for every command (ADR-0038 5a).
   2. A handler of its own in `doctor` for SIGTERM and SIGHUP. It would drift from `run_async`.
b. **Logging:** `run_async` shows on standard error the warnings of anyone and the records of Bombarda for the duration of the work. (1) Accept it; the path of `doctor` logs only when a program cannot be stopped or reaped, so a normal run prints nothing new. (2) Filter the records out, as `list` does for the devices that are not ready.
c. **The Ctrl+C message:** (1) `doctor` prints `Interrupted by SIGINT` on standard error, like `run` and `list`. (2) Keep it silent, with a special case.
d. **A signal before the asynchronous work** (configuration check, composition, inputs of the checks): (1) keep the `KeyboardInterrupt` handler, so that Ctrl+C still exits `130`, and leave SIGTERM and SIGHUP their default action, as ADR-0038 h says for every command. (2) Handle the signals there too. Nothing is running yet, so there is nothing to stop.
e. **A signal after the checks:** (1) it wins over the result, as in ADR-0038 h: exit code of the signal and no report. (2) The report wins when it is complete.

## Decision
**a.** Option 1: `doctor` runs `use_case.run` through `run_async`, with no new helper.
**b.** Option 1: the logging of `run_async` applies. A normal `doctor` writes exactly what it wrote before.
**c.** Option 1: the first SIGINT, SIGTERM or SIGHUP cancels the checks, ends the program a check is running, writes `Interrupted by SIG…` on standard error and exits 130, 143 or 129, without a traceback and without the report. Later signals are ignored while the teardown runs, and a signal that was ignored at start stays ignored.
**d.** Option 1: the existing `KeyboardInterrupt` handler stays around the steps before the work.
**e.** Option 1: no special case. The report is rendered after `run_async` returns, outside the signal handling, as `list` does.

## Consequences
- **ADR-0042 4a is reversed** for `doctor`, because ADR-0053 gave it something to tear down. [ADR-0042](0042-milestone-2-hardening.md) d, the "Exit code" paragraph of [ADR-0039](0039-doctor-checks-and-exit-code.md) and the follow-up of ADR-0053 on `doctor` are amended in their headers, and their text is not touched.
- Every command now handles the three signals during its asynchronous work, and ADR-0038 h applies to `doctor` again.
- **`doctor` has a new line on standard error** after Ctrl+C: `Interrupted by SIGINT`. Its standard output and its exit codes (0 and 2, [ADR-0039](0039-doctor-checks-and-exit-code.md)) do not change.
- A signal before the asynchronous work keeps its default effect, which is the same for `run` and `list`.
- A stop waits for the running program to end, up to the grace and reap bounds of ADR-0053 (about 8 s in the worst case).
- **Later signals stay ignored until `asyncio.run` has returned.** `doctor` runs its checks with `asyncio.gather`: when a signal cancels them, the checks that hold nothing end first and end the work, while a check that stops a program is still tearing down. `run_async` therefore leaves the three signals ignored from the end of the work until `asyncio.run` returns, and then puts back the handlers it found. Before, `run_async` put them back at the end of the work, so a second SIGTERM in that window ended the process in the middle of a stop. `run` and `list` gain the same protection.
- **Residual, measured:** the checks that use sockets run in a worker thread that cannot be cancelled, and `asyncio.run` waits for it before the command exits. Against an adb server that accepts the connection and never answers, the listing of the devices (`devices_text`, 10 s per socket operation) held the stop for 9.0 s after SIGTERM. The check of the adb server itself waits for the connection, at most 3 s (`adbutils` connect timeout), and the probes of the model server at most 3 s (`HttpEndpointProbe`, measured 3.0 s). A normal server answers at once, so the worst case needs a wedged server. It is not fixed here: it needs a cancellable socket call, which is a change to the transport.
