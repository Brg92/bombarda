# ADR-0058 — Wiring `run --blind`: session flow, signals, cancellable adb sockets

- **Status:** Accepted
- **Date:** 2026-12-23
- **Originating open decision:** D-56

## Context
Backlog task M3-8b connects the session orchestrator of [ADR-0056](0056-session-orchestrator-rules.md) to the command line: from `bombarda run -p <package> --blind` to a session on a device, its summary and its exit code. Wiring it shows where the existing pieces do not fit together:

- Only `--blind` can run. The orchestrator refuses model navigation when it is built, which is after a device was taken, and perhaps after an emulator was started.
- `SessionContext` needs a `DeviceInfo`; `session_device` gives only the id, and a started emulator was never listed.
- `run_async` cancels the work on the first stop signal and ignores the later ones ([ADR-0038](0038-list-emulator-start-and-signals.md) h). The orchestrator has `interrupt()`, whose second call shortens the optional waits of `TEARDOWN`, and no such call could reach it.
- The blocking adb socket calls run in worker threads that a cancellation cannot interrupt ([state machine §5.8](../07-state-machine.md#58-ctrl-c-and-termination-signals), [ADR-0008](0008-async-core-thread-bridged-adapters.md)). `asyncio.run` waits for them, so a stop can take up to 12 s, or 9 s for `doctor` ([ADR-0055](0055-signals-of-doctor.md)).
- The orchestrator raises an unexpected error again after `TEARDOWN`. It reaches the entry point of [ADR-0054](0054-exit-code-of-unexpected-errors.md), which prints the traceback without masking secrets, and the findings of the session are lost.
- The static analyzer refuses a `.apks` archive on the host ([ADR-0047](0047-static-mapper-reading-an-apk.md)), so `--apk` cannot analyze the file it installs.

## Options considered
1. **Model navigation (a).** (1) Refuse it in `run`, before any device contact; (2) map the error of the orchestrator after the device is taken; (3) exit `3`, which means inconclusive and would not fail a job as a tool error does.
2. **Session flow (b).** (1) A use case in `application/`; (2) the flow written in the command module.
3. **Signals (c).** (1) `run_async` offers each stop signal to a callback; (2) plain cancellation, with no second signal for the session.
4. **Blocking sockets (d).** (1) A stop shuts down the sockets of the call; (2) only bound the call inside `TEARDOWN`, which leaves the thread holding the process; (3) leave it.
5. **Unexpected error (e).** (1) The session masks and logs it and returns the `ERROR` outcome; (2) the command line catches and masks it, with no summary.
6. **`--apk` (g).** (1) Install, then map the installed package as `-p` does ([ADR-0052](0052-mapping-an-installed-app.md)); (2) analyze the local file, which works for `.apk` only.

## Decision
Option 1 of each.

**a. Model navigation.** After the flags are validated, and before anything is composed or any device contacted, `run` without `--blind` exits `2` with one line that names the milestone of model navigation (M5). `NavigationNotAvailable` stays in the orchestrator as the inner guard.

**b. Session flow.** `application/run_session.py` holds the two preparation steps and the function that builds the `SessionContext` and runs the orchestrator; the command module parses, composes, runs and renders. `SessionDevice` carries the `DeviceInfo` of the device. A started emulator is listed once more to read it. The secrets of the context are empty until credentials exist (M5).

**c. Signals.** `run_async` takes an optional `on_stop`, called for every stop signal, that says whether it handled the signal. While the orchestrator runs, `run` handles it with `interrupt()`, and the work is not cancelled. Before that, while the device is taken, an emulator boots or the user chooses, and for `doctor` and `list`, the first signal cancels the work as before. The exit stays `128 +` the number of the first signal. A second signal during `TEARDOWN` only shortens its optional waits.

**d. Cancellable sockets.** `run_blocking` covers sockets too: every connection the transport opens during such a call is registered with it, and a stop shuts the registered sockets down, so that a blocked read returns at once. The call then ends as stopped, whatever it read, and nothing is mapped or logged as a device failure. Every threaded adb socket call of the driver, of the server check, of the diagnostics and of the emulator start goes through it.

**e. Unexpected errors.** `SessionOrchestrator.run` no longer raises an `Exception`: it logs the traceback once, masked with the secrets of the session, and returns the `ERROR` outcome, whose `error` is one masked line. An exception raised by `TEARDOWN` itself leaves no outcome to return: it is logged the same way and raised again as `SessionFailed`, whose message is masked and which carries no cause, so that no unmasked text reaches the entry point. Cancellation propagates as before.

The command line keeps the lines of a masked traceback, each escaped, which is an exception to the one line for each record of [ADR-0038](0038-list-emulator-start-and-signals.md) f.

**f. Output.** The session and the device as before, one line when the session starts, no live progress, then the summary ([ADR-0057](0057-end-of-run-summary.md)) on standard output. For an `ERROR` end the reason follows on standard error, and after a signal `Interrupted by SIG…`. The summary is printed inside the asynchronous work, so that a signal exit cannot drop it. The exit code is `exit_code(outcome)`, unless a signal wins. An error before the session ends the command as before, with no summary.

**g. `--apk`.** `BOOTSTRAP` installs the artifact and then maps the installed package, as `-p` does. It is one path for `.apk` and `.apks`, and what is analyzed is what is on the device. The app is not uninstalled: the specification does not ask for it, and restoring the device is M4-7 and M7.

**h. Seed.** The `Repeat with:` line of an interactive run stays before the session, and the summary ends with the seed.

`--save`, `--out`, `--wipe`, `--polite`, `--no-pin`, `--no-redact`, `--mapping` and `--source` are checked and have no effect yet.

## Consequences
- **Amends ADR-0056:** an unexpected error no longer leaves `run` as itself (e).
- **Amends ADR-0038:** later signals are no longer ignored by `run` while a session runs: they reach `on_stop` (c).
- **Amends ADR-0055 and state machine §5.8 / ADR-0008:** a threaded adb socket call can now be stopped, which closes the measured residual of `doctor`. What remains: a TCP connection still being opened, bounded by the 3 s connect timeout of `adbutils`; the probes of the model server, which are not adb; and a command already on the device, which its `timeout -s KILL` ends.
- A `.apk` run also pulls what it installed, which counts as setup time.
- A started emulator costs one more device listing.
- **M5** removes the refusal of model navigation (a) and fills the secrets (b).
- **M3-10** measures how much of the intent pass a `light` run of 3 minutes reaches.
