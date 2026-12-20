# ADR-0053 — How programs are run and stopped

- **Status:** Accepted
- **Amended by:** ADR-0055 (the follow-up on `doctor` is closed)
- **Date:** 2026-12-19
- **Originating open decision:** D-51

## Context
Every program the Android transport starts (`adb install-multiple`, `aapt2 dump`, `retrace --version`, `adb start-server`, `emulator -list-avds`, `adb emu kill`) runs with `subprocess.run` inside a worker thread. A stop signal cancels the task that awaits the thread ([ADR-0038](0038-list-emulator-start-and-signals.md) h), but a thread cannot be cancelled: the program goes on until it ends or its timeout expires, and `asyncio.run` then waits for the default executor before the process can exit. A Ctrl+C during the install of a large APK, during `aapt2 dump` (60 s) or during `retrace --version` (30 s) hangs the command for up to that long. `subprocess.run` kills only the direct child when its timeout expires, so a grandchild, such as the `java` that a launcher script starts, stays behind.

The session loop (M3-8) and the crash sentinel (M3-4) need a dependable way to stop a program the moment the session is cancelled, and every later program call will follow the pattern chosen here. The transports are thin and block ([ADR-0019](0019-testing-strategy.md), the device boundary); composite blocking functions (`ApkReader`, `AndroidStaticAnalyzer._analyze`) run several programs in one worker thread. Bombarda starts the adb server only with the `adb` of the system ([ADR-0031](0031-runtime-dependency-licenses.md)) and never restarts or kills it ([ADR-0033](0033-android-device-detection.md), [ADR-0044](0044-devices-without-usb-access.md)): the server must survive.

## Options considered
**a. Mechanism**

1. **Keep the transports blocking and add a cancellation bridge.** The runner starts the program and waits on it. An async helper runs the blocking call in a thread and, when its task is cancelled, asks that thread to stop and waits for it, bounded, before the cancellation goes on. The request reaches the runner through a `ContextVar`, so composite functions need no new parameter. Small diff; a thread lives up to the grace period after a cancel.
2. **`asyncio.create_subprocess_exec`.** No thread at all, but every subprocess method becomes asynchronous and the composite callers and the `StaticAnalyzer` and `ApkReader` protocols are split into async steps: a much larger change in code that other tasks edit at the same time.

**b. Reaching what a program starts**

1. **A session of its own for each program and a signal to its process group,** SIGTERM and then SIGKILL, on a stop and on a timeout.
2. **Signal the direct child only,** as today. A grandchild stays behind.

**c. Grace.** 2 s between SIGTERM and SIGKILL, or longer for `adb install-multiple`. The `adb` client does no cleanup on SIGTERM, and the device drops an abandoned install session by itself, so a longer wait buys nothing.

**d. `adb start-server`.** The client forks the server, which must survive. Run it like the others, or without a group kill.

**e. Timeouts and errors.** Keep them as they are, or map a cancellation to an error.

**f. Where `doctor` is stopped.** `doctor` runs its use case with its own `asyncio.run`, not through `run_async`.

## Decision
**One way to run a program, in `transport/process.py`, and one async bridge to call it.**

- **a.** Option 1. `run_blocking(function, *args)` replaces `asyncio.to_thread` wherever the function can start a program. It runs `function` in the default executor with a context that holds a stop request. When the awaiting task is cancelled it sets the request, waits for the thread to end (shielded, at most the grace, the reap bound and one second), and re-raises the cancellation. It never turns a cancellation into an error and logs nothing for it. `run_program` checks the request before it starts a program and while it waits, so a composite function cancelled during its first program never starts the next.
- **b.** Option 1. A program starts with `start_new_session=True`. To stop it, the group gets SIGTERM; the runner waits for the leader to end without reaping it (`os.waitid` with `WNOWAIT`), whatever the leader's exit; then the whole group gets SIGKILL, which ends a grandchild that ignored SIGTERM; and only then is the leader reaped, with `Popen.wait()` and never `os.waitpid`, so that its exit code is the true one. The group is signalled before the reap and never after: a reaped leader's id can be reused. A session of its own also keeps a Ctrl+C in the terminal from reaching the program, so Bombarda orders the teardown ([ADR-0038](0038-list-emulator-start-and-signals.md) h) and the program does not print its own error racing the "Interrupted by SIGINT" line.
- **c.** 2 s for every program, `adb install-multiple` included: one constant, overridable by a keyword argument. After SIGKILL the reap is bounded by a few seconds, as `emulator.py` does.
- **d.** `adb start-server` goes through the same helper, without a session of its own and without a group signal: on a stop or a timeout only the client is terminated, then killed, and no process group that could hold the server is ever signalled.
- **e.** Timeouts, error types and messages are unchanged and applied by the runner. A timeout now ends the whole group, which it did not before. Output is written to files, as `ToolTransport.run` did, and read after the program has ended.
- **f.** On Python 3.11+, `asyncio.run` installs a SIGINT handler that cancels the main task, so a Ctrl+C in `doctor` reaches `run_blocking` without a change in the `cli` package; `doctor` then catches the `KeyboardInterrupt` that `asyncio.run` raises and exits 130. A test at the level of the bridge proves the stop.

The existing rules stand: [ADR-0019](0019-testing-strategy.md), [ADR-0024](0024-session-end-rules-and-exit-codes.md), [ADR-0035](0035-emulator-autostart.md) g (the emulator, started by `launch`, keeps its own bounded stop) and [ADR-0038](0038-list-emulator-start-and-signals.md) h are not amended.

## Consequences
- **Later program calls follow this pattern.** M3-4 (log stream), M3-8 (session loop) and later platforms start a program through `run_program` (or `stop_group` for a long-running one) and call it with `run_blocking`. `subprocess` stays imported by `transport/` only.
- **A timeout ends the group.** What a program started and left behind is killed when its time is up.
- **`asyncio.run` no longer waits on a program.** After a cancellation the CLI exits within the grace period, the reap bound and a small margin.
- **A thread lives up to about 8 s after a cancel** in the worst case. It is waited for, so `asyncio.run` never waits on it silently. If it does not end, the bridge logs a warning and lets the cancellation go on.
- **A program no longer dies with its terminal.** Because each program has a session of its own, a hangup of the terminal and a SIGTERM reach Bombarda and not the program. `list` and `run` stop their programs on SIGHUP and SIGTERM (`run_async`); `doctor` does not handle them, so the process ends at once and a tool it was running stays until it ends or times out, at most 30 s for `retrace --version` or `java -version`. This is an open follow-up introduced here, for a backlog line before M3-8; the `cli` package is not changed by this decision.
- **SIGKILL of Bombarda itself** leaves the programs running until they end on their own: nothing can intercept it, and it is bounded by the timeouts of the tools.
- **Residual steps that cannot be interrupted:** the calls of `adbutils` (`_shell`, `pull`), which are sockets bounded by their timeouts and not processes, and file work (`extract_apks`, `read_toc`, copying a file).
- **A program that daemonizes into another session** escapes the group signal. That is wanted for the adb server and accepted elsewhere.
- **Not covered:** `EmulatorTransport.launch`, whose process is stopped by `shut_down` ([ADR-0035](0035-emulator-autostart.md) g).
