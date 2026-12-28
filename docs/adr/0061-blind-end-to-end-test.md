# ADR-0061 — The blind end-to-end test on the dummy app

- **Status:** Proposed
- **Date:** 2026-12-28
- **Originating open decision:** D-59

## Context
Backlog task M3-10 tests `bombarda run -p dev.bombarda.dummy --blind` end to end on the dummy app, which is the exit criterion of M3, and runs on a device the checks that [ADR-0051](0051-intent-fuzzer-rules.md), [ADR-0056](0056-session-orchestrator-rules.md) and [ADR-0058](0058-wiring-the-blind-session.md) left to it.

- The [work plan](../01-work-plan.md) asks for all eleven M3 entries detected and deduplicated in `--blind`. ANR-01, NAT-01 and FLOOD-01 have no exported trigger ([ADR-0046](0046-dummy-app-build-and-triggers.md)), and the only vector of M3 is the intent fuzzer: nothing in M3 taps a button.
- INT-02 is in the per-key part of the systematic pass, so a `light` run of 3 minutes may not reach it.
- `run` prints no progress and records no command that can be read afterwards.
- ADR-0056 estimates 5 to 6 s for each intent. The session waits for nothing between intents, so the time is expected to go into restarting the app after a crash.

## Options considered
**The three entries with a button:**

1. A separate device test that runs the Android sentinel while the test taps each button.
2. Taps from outside during a live `run --blind`: closer to the wording, but racy, since the fuzzer keeps bringing other activities to the front.
3. Exported triggers: refused by ADR-0046, as they change the intent surface under test.
4. A tap vector in M3: the scope of M4.

**The end-to-end test:** the real command as a child process; or the session run in the test process with the real adapters.

**The order of a seed:** compare what two sessions send, read through the driver; or a new output of `run`.

## Decision
Option 1 for the buttons, the real command as a child process, and the order read through the driver.

- **Exit line.** INT-01, INT-02, INT-04, INT-05, DL-01, DL-02, LOW-01 and LOW-02 are detected and deduplicated by `run --blind`. ANR-01, NAT-01 and FLOOD-01 are detected and deduplicated by the session's sentinel on a device, and found by blind navigation from M4. This amends the Exit line of M3 and, for M3, ADR-0046.
- **End-to-end test.** `tests/e2e/test_dummy_blind_run.py`, opt-in with `BOMBARDA_TEST_DEVICE`, installs the committed dummy app, clears its data, runs `python -m bombarda run` with a fixed seed, reads the summary and the exit code, and uninstalls the app. A second case stops a session with Ctrl+C and expects the summary and exit code 130.
- **Oracle.** An entry is one group, identified by its kind, error type and top application frame, since the summary names no component. A missing entry, an entry in two groups and any other group fail the test, CTRL-01 included. LOW-01 and LOW-02 have severity LOW. Occurrences are not counted: they depend on process starts and, on Android 16, on the restart of the crashed service.
- **Same seed, same order.** Two sessions of one minute, run in the test process with a driver that notes each intent, send the same distinct intents in the same order over their common length; a third with another seed does not. Repeats are left out, since what is sent again after a crash depends on timing.
- **Buttons.** `tests/e2e/test_dummy_buttons.py` launches the app, taps the button at the bounds `uiautomator` gives, and expects one failure of the right kind and one group.
- **Offline.** The summary parser, the oracle and the screen reader have unit tests that run in CI, against the renderer and the golden samples.
- **Disagreement.** A device that disagrees fails the test. It is neither loosened nor marked as expected.

## Measurements
To be recorded from the device runs: the duration of the end-to-end test, intents per minute, what a `light` run of 3 minutes reaches, where each entry is first hit, the delay from a crash to its detection under load, and the answers of `am` on Android 10 and 16.

## Consequences
- M3 closes with three entries proven at the sentinel and the grouping, not through the whole command.
- The end-to-end test depends on the text of [ADR-0057](0057-end-of-run-summary.md) and on the method names of the dummy app.
- INT-04 has one case in the safe pass: a service start refused then, and not sent again, loses the entry.
