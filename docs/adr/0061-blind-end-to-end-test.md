# ADR-0061 — The blind end-to-end test on the dummy app

- **Status:** Accepted
- **Amended by:** ADR-0062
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
- **ADR-0051.** This amends [ADR-0051](0051-intent-fuzzer-rules.md) on what `am` does: a comma inside a list item written `\,` reaches the app with the backslash, and an explicit broadcast to a receiver that does not exist is read as delivered, not as a failure. The measurements are under "What `am` does".
- **End-to-end test.** `tests/e2e/test_dummy_blind_run.py`, opt-in with `BOMBARDA_TEST_DEVICE`, installs the committed dummy app, clears its data, runs `python -m bombarda run` with a fixed seed, reads the summary and the exit code, and uninstalls the app. A second case stops a session with Ctrl+C and expects the summary and exit code 130.
- **Oracle.** An entry is one group, identified by its kind, error type and top application frame, since the summary names no component. A missing entry, an entry in two groups and any other group fail the test, CTRL-01 included. Severity is not asserted, since it follows the attribution below. Occurrences are not counted: they depend on process starts and, on Android 16, on the restart of the crashed service.
- **Same seed, same order.** Two sessions of one minute, run in the test process with a driver that notes each intent, send the same distinct intents in the same order over their common length; a third with another seed does not. Repeats are left out, since what is sent again after a crash depends on timing.
- **Buttons.** `tests/e2e/test_dummy_buttons.py` launches the app, taps the button at the bounds `uiautomator` gives, and expects one failure of the right kind and one group.
- **Offline.** The summary parser, the oracle and the screen reader have unit tests that run in CI, against the renderer and the golden samples.
- **Disagreement.** A device that disagrees fails the test. It is neither loosened nor marked as expected.

## Measurements
One session on an Android 16 emulator (API 36, `BE4B.251210.005`, x86_64), seed 7, `--duration 30`, on 2026-12-28, with a driver that notes each intent.

- **Throughput.** 7,505 intents in 1 h 00 min of wall time, 125 a minute; about 900 a minute between recoveries. The safe pass of 981 cases was completed.
- **Time.** Sending an intent takes 64 ms on average. The session spent 86% of the hour in 511 pauses of about 6.1 s each, recovering from a crash, mostly the 5 s settle window. ADR-0056's estimate of 5 to 6 s for each intent does not hold.
- **Detection.** From a crash to its event: median 0.56 s, maximum 2.44 s, within the 5 s window.
- **First hit of each entry**, as the number of the last intent sent before the crash and the elapsed time: LOW-01 and LOW-02 at the first launch (2 s), DL-02 2 (8 s), DL-01 6 (9 s), INT-01 26 (23 s), INT-05 56 (43 s), INT-04 78 (56 s), INT-02 299 (2 min 53 s).
- **A default run.** INT-02 was first hit at 2 min 53 s with seed 7. Whether a `light` run of 3 minutes reaches it depends on the seed, and such a run was not measured.
- **Duration of the test.** `--duration 5`, about 10 minutes of wall time; the default of `light` stays 3 minutes.
- **Refusals.** 144 intents were refused, all to the service; its one crashing case was delivered 6 times and refused once.

- **Device tests** on the same emulator, 6 of 6 passed in 18 minutes. The catalog run of 5 minutes (10 min of wall time, 1,194 commands, 732 of 981 cases) found each entry once. Ctrl+C ended a run in 0.1 s. Two sessions of one seed sent the same order and another seed did not. ANR-01 was detected 6.3 s after the tap, NAT-01 0.8 s and FLOOD-01 1.4 s.

### What `am` does (the checks of ADR-0051)
On the Android 16 (API 36) and Android 10 (API 29) emulators, with the commands built and sent by the code of the driver. Both gave the same results.

- Each oracle intent crashes the dummy app as the catalog says, and CTRL-01 does not.
- **Delivered:** `Starting: Intent {…}`, also with `Warning: Activity not started, intent has been delivered to currently running top-most instance.`; `Starting service: Intent {…}`; `Broadcasting: Intent {…}` then `Broadcast completed: result=0`.
- **Failed, and read as such:** an unknown activity (`Error type 3`, `Error: Activity class {…} does not exist.`), an unresolved action (`Error: Activity not started, unable to resolve Intent {…}`), an unknown service (`Error: Not found; no service started.`), a service of an app that is not running (`Error: app is in background uid null`) and a protected broadcast (a `SecurityException`, printed after `Exception occurred while executing 'broadcast':` on Android 16 and after `Security exception:` on Android 10).
- **Read as delivered:** an explicit broadcast to a receiver that does not exist, which `am` answers like any other.
- **Size:** an extra of 65,000 characters is delivered. From 100,000 characters the adb connection is closed, which the transport reports as an unreachable device. The exact limit between the two was not looked for; the 64 KiB of the driver stays below it.
- **Hostile values:** 78 commands with shell syntax or option-like text in an extra value, an extra key, a list item, the data, the action and a category were all started, and none ran anything on the device. The same text unquoted did.
- **A comma in a list item:** `am` reads `a\,b` as one item, but keeps the backslash, so the app receives `a\,b` and not `a,b`. ADR-0051 says a comma inside an item is written `\,` "as `am` reads it"; a list item holding a comma does not arrive as written. The driver is unchanged.

Both of the last two answers contradict [ADR-0051](0051-intent-fuzzer-rules.md). A list item holding a comma is not delivered as written, and an unknown component, which the driver is meant to report as a failure, is reported as delivered when it is a receiver. The driver is unchanged; the follow-up is noted on backlog task M4-11.

### The test on Android 10
The button tests passed 3 of 3. **The catalog run of 5 minutes failed: INT-04 was missing**, with the other entries found once each. See the second known limit below.

### On a phone: Samsung A50 (Android 11)
Two passes. The device tests did not all pass.

| Test | Result |
|---|---|
| FLOOD-01 button | passed, detected 1.7 s after the tap, in both runs of the first pass |
| NAT-01 button | first pass: one `SIGSEGV` in the crash buffer reported as two native crashes, 3.7 s and 3.8 s after the tap. Second pass: five taps, each one event and one group, 1.5 s to 1.6 s after the tap |
| ANR-01 button | never raised: one run in the first pass and three tries in the second |
| Catalog, 5 min | failed: INT-04 missing, the other entries found once each; active 5 min 02 s, total 10 min 10 s, 528 of 981 cases, inconclusive note |
| Recorded session, 5 min | 812 intents, 524 of 981 cases, INT-04 missing again, inconclusive note |
| Ctrl+C | passed, stopped in 0.2 s |
| Same seed, same order | passed, 65, 66 and 60 distinct intents |

In the first pass `adb install` twice gave no answer in 180 s. It answered in 6 s and 11 s when timed in the second.

**NAT-01.** Over the five taps the `am_crash` record followed the first line of the `DEBUG` dump by 0.85, 0.57, 0.56, 0.53 and 0.55 s, inside the 1 s merge window of [ADR-0050](0050-crash-sentinel-rules.md). The double report of the first pass did not happen again and its cause is not established: the event log of that run was not kept.

**ANR-01.** The trigger of [ADR-0046](0046-dummy-app-build-and-triggers.md) worked in each try: the tap blocked the main thread, and a key event waited about 9 s to be processed. The second key was delivered to the busy window although the first was unprocessed. No `am_anr` was logged, no dialog was shown and the process was not killed; the app then handled the keys and closed its activity. ANR-01 is not detected on this phone because the system raised no ANR, so it is a limit of the device and the sentinel is unchanged.

**Detection delays under load**, from the recorded session, 104 failures: median 0.60 s, maximum 2.62 s, none above the 5 s settle window.

The device log of the first pass shows a restart of `SyncService` being scheduled during the catalog run, which is consistent with the lost intent below. The INT-04 loss on the phone was not investigated further.

### Not run
Android 17: not run, no USB permission on the host for the only Android 17 phone.

## Known limit: which command a crash is attributed to
The session takes the last command started before the crash as its trigger ([state machine](../07-state-machine.md) §4.2). Intents go out about every 60 ms and an app dies later than that, so the last command is often not the cause. Grouping is not affected, as it reads the stack; the history of a crash, the trigger and the severity are.

Measured on the API 36 emulator, seed 7, `--duration 5`:

| | As it is | With a trial pause of 0.25 s after each intent |
|---|---|---|
| Failures | 159 | 112 |
| Blamed on an intent to another component | 74 | 2 |
| Blamed on the force stop of a recovery, so HIGH instead of MEDIUM | 11 | 0 |
| Intents sent | 1,229 | 298 |
| Cases of the safe pass reached | 732 | 213 |

The other 74 failures of the first column named the component that crashed, which does not prove that the blamed intent was the one that caused the crash. The two misses with the pause were `SyncService`, which crashed 0.37 s and 0.52 s after its intent. In the 30-minute run two groups were CRITICAL; the cause of that was not checked.

The pause was not adopted. No fixed value holds across devices: on a Samsung A50, converted crash times of INT-01 and DL-01 fell 0.35 to 0.43 s after `am start` (M3-12), already past 0.25 s. Backlog task M3-21 attributes a crash by the component in its stack instead.

## Known limit: an intent sent to a dying app is lost
Intents go out about 50 ms apart and a crash is detected about 0.55 s after it happens, so several intents are sent to a process that is already dying. `am` accepts them, and they never run.

Seen on the Android 10 (API 29) emulator with seed 7:

- In the catalog run the device log holds `Application dead when creating service` for `SyncService`.
- In a shorter recorded run the intent of INT-04 was the 81st, sent 46 ms after the one before it and answered as delivered. The device log then shows a restart of the crashed service scheduled, and 9 ms later the force stop of the recovery, which cancels it.

INT-04 has one crashing case, sent once in the safe pass, so losing it loses the entry. The API 36 emulator found it in both catalog runs; the loss depends on timing, so that does not rule it out there. The catalog test stays strict and fails when this happens. Backlog task M3-21 sends again, after recovery, the commands that followed the one a crash is attributed to.

## M3 accepts an inconclusive run
M3 accepts a run that detects and groups every reachable entry and exits 1, although its summary says `recovery used up its allowance; the run is inconclusive`. Findings take precedence over inconclusive in the exit code ([ADR-0024](0024-session-end-rules-and-exit-codes.md)). The test asserts exit 1 and does not assert the note.

Every run below ended on `active time used up`, with that note:

| Run | Active time | Total time |
|---|---|---|
| Catalog, Android 16 (API 36), 5 min | 5 min 05 s | 10 min 13 s |
| Catalog, Android 10 (API 29), 5 min | 5 min 01 s | 10 min 08 s |
| Measurement, API 36, 30 min | 30 min 02 s | 1 h 00 min 09 s |
| Recorded session, API 29, 2 min | 2 min 00 s | 4 min 14 s |

A crash costs about 6 s of recovery and the allowance equals `--duration`, so on the dummy app it runs out and later recoveries are charged to the active time. In the 30-minute run about 22 of the 30 active minutes were recovery, estimated from 511 pauses of 6.1 s. A longer `--duration` does not help, as the allowance grows with it. The cost is less testing than asked for. Backlog task M4-12 looks at it; the re-sending of M3-21 adds recovery time too.

## Consequences
- M3 closes with three entries proven at the sentinel and the grouping, not through the whole command.
- The end-to-end test depends on the text of [ADR-0057](0057-end-of-run-summary.md) and on the method names of the dummy app.
- INT-04 has one case in the safe pass: a service start that is refused or lost then, and not sent again, loses the entry.
