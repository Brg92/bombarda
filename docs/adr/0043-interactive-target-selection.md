# ADR-0043 — Interactive choice of the device and the app

- **Status:** Accepted
- **Date:** 2026-12-11
- **Originating open decision:** D-41

## Context
Backlog task M2-5 makes `bombarda` without a target usable: §2.A of the specification asks for a list of the third-party apps of the connected device from which the user picks one, and [ADR-0012](0012-single-device-per-session.md) says that with several devices and no `--device` Bombarda asks, or fails in `--ci` mode. Several points are not decided:

- §2.A and §3.B do not say what happens without a terminal, as in a pipe, under cron or in a CI job without `--ci`. [ADR-0032](0032-cli-flag-validation.md) rule 2 reads a missing `--apk` and `--package` as interactive selection.
- The work of `run` is asynchronous and `SIGINT`, `SIGTERM` and `SIGHUP` cancel it ([ADR-0038](0038-list-emulator-start-and-signals.md) h). A blocking read on the thread of the event loop is retried after a signal, so the cancellation would wait for the Enter key; a read on another thread keeps the process alive until the line comes.
- Where the choice lives, what it shows, and how a run made with it is repeated.

## Options considered
1. **A prompt without a terminal:** (a) refuse; (b) read the answer from the pipe. (b) lets a forgotten flag hang a CI job, or pick an app from stray input.
2. **Reading a line:** (a) `input()` or `typer.prompt()`; (b) either on a worker thread; (c) the terminal registered with the event loop. Only (c) lets a signal cancel the wait.
3. **The menu:** (a) numbered lines and a text filter; (b) arrow keys, with a new runtime dependency and its tree, harder to test.

## Decision
`run` asks only in a terminal and refuses a missing app anywhere else, reads the answers without blocking the event loop, and prints how to repeat the run without questions (options 1a, 2c and 3a).

**a. When a session is interactive.** Without `--ci`, and with both standard input and standard output on a terminal; a closed stream is not one. `cli.py` decides it once and passes it down as a value. `TERM` and the `CI` variable do not count.

**b. No app outside a terminal.** Without `--apk` and `--package`, a session that is not interactive is refused with one line that names `--package`, `--apk` and `bombarda list`, with exit code `2`, before any device or emulator is contacted. This adds to ADR-0032 rule 20, which keeps its own message for `--ci`.

**c. Placement.** `bombarda.application` holds the protocol of a chooser (one method for the device, one for the app), the steps that use it and the error of a choice that cannot be made. That error is not a domain error: the domain does not change. The terminal side, drawing and reading, is in `cli.py`.

- The device choice goes in front of the error of ADR-0038 c: it is offered with several ready devices and no `--device`, only when the session is interactive. Only ready devices are offered, with one line that points to `bombarda list` and `bombarda doctor` for the others. `run` gets no second way to find them.
- `list_targets` is **not** reused, although ADR-0038 i expected it: it reads the apps of every ready device, and the choice of the device comes first. The apps are read only on the chosen device, through the same `list_apps` call as `list`.
- The app choice is a separate step, made while the session holds the device, so that an emulator started for it is stopped when no choice is made. An emulator started because no device is ready is not a choice.

**d. Reading the answers.** The file descriptor of standard input is registered with the event loop and read with `os.read`; the registration is removed in a `finally`. The bytes go through an incremental UTF-8 decoder, and what follows the first line is kept for the next prompt. The terminal settings are not changed: the line is edited and Ctrl+C sends `SIGINT` as usual. A signal therefore cancels the wait at once, the teardown runs and the exit code is `128 + n`. The end of the input (Ctrl+D, or a terminal that is gone) makes no choice and exits `2`.

**e. The menu.** Numbered lines and a prompt. Devices have the heading that `list` gives them. Apps are sorted by package name and listed with their version, under their number and a hint to type part of a package name. An answer made of digits is a number. Any other text selects the app with exactly that package name, or the only one whose name contains it ignoring case; with more, they are shown **with their original numbers** and the question is asked again, and with none one line says so. An empty answer or an unknown number is asked again; there is no limit of attempts. A device with no third-party apps, or whose apps cannot be read, exits `2` and suggests `--apk`. System apps are not offered. Text from the device is escaped to stay on its line, as in `list`.

**f. After the choice.** When the user was asked something, standard output gets the chosen app (`Target:`) and a line `Repeat with: bombarda …`, built with `shlex.quote`. It holds `-d`, `-p` or `-a`, the flags that were typed and the seed. It does not hold:

- values that were not typed: with `--model` on the line, the `llm.api_base` of the configuration file would no longer apply ([ADR-0034](0034-configuration-file-loading.md));
- `--api-base`, which may hold credentials; when it was typed, a note on standard error says to add it again;
- the serial of an emulator that Bombarda started, which changes from run to run; a note on standard error says so.

**g. Order.** The flags and the configuration are checked first, then the device is chosen, then the app. A `--device` that is not connected stays an error, with no offer of another one. Whether the app of `--package` is on the device is still not checked here.

## Consequences
- ADR-0012 is now enforced in full: an interactive choice, or an error.
- **Adds to specification §2.A and §3.B:** `bombarda` without a target needs a terminal. `bombarda | tee log` is not interactive and needs `--package` or `--apk`, and `--device` with several devices. There is no `--yes` flag.
- No new dependency.
- A repeated run reads `BOMBARDA_MODEL` and the configuration file again, so it can use another model when none was typed.
- After a run on an emulator that Bombarda started, the repeat line starts one again only if no device is ready by then.
- A long list of apps scrolls past, and there are no arrow keys.
- Text typed before a prompt is shown is read by that prompt, as in a shell.
- Digits are never a filter.
