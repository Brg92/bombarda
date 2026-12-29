# Session State Machine

> Status: **draft** (backlog task M0-5). Design only: no product code.
> The questions raised by this design are decided as SM-1 … SM-12 ([§9.2](#92-decisions)); the session end rules and exit codes are in [ADR-0024](adr/0024-session-end-rules-and-exit-codes.md). Other numeric limits are initial values to tune ([§7.4](#74-parameters)).

References: [Specification §4.B](00-specification.md) · [Domain model](06-domain-model.md) · [Work plan](01-work-plan.md) · [Spikes](05-spikes.md) (S-01, S-03, S-06) · [Crash catalog](../fixtures/dummy-app/CRASH-CATALOG.md) (BOOT-01) · ADRs [0004](adr/0004-intensity-and-navigation-axes.md), [0008](adr/0008-async-core-thread-bridged-adapters.md), [0010](adr/0010-session-duration.md), [0011](adr/0011-replay-and-rerun.md), [0012](adr/0012-single-device-per-session.md), [0019](adr/0019-testing-strategy.md), [0020](adr/0020-crash-classification-rules.md), [0021](adr/0021-masking-known-secrets.md), [0022](adr/0022-chaos-vectors-per-intensity.md), [0023](adr/0023-polite-best-effort.md), [0024](adr/0024-session-end-rules-and-exit-codes.md), [0025](adr/0025-ui-tree-rules.md), [0026](adr/0026-sessions-with-nothing-to-try.md)

---

## 1. Scope and vocabulary

The state machine is part of the application layer. It drives one session on one device ([ADR-0012](adr/0012-single-device-per-session.md)) through the ports of the domain model, and it is the only component that decides when a command may run. The orchestrator owns the current state, which is not part of `SessionContext`, and announces every change with a `PhaseChanged` event for observers such as the terminal UI (SM-9; [domain model §4](06-domain-model.md#4-domain-events)).

| Term | Meaning |
|---|---|
| **State** | One of the six session states below. A *screen* is a `ScreenState` / `StateHash`; the domain event `StateChanged` is about screens, not about these states |
| **Active states** | `INFILTRATING`, `EXPLORING`, `STRESSING` |
| **Failure** | A `CrashDetected` whose `crash.kind.is_failure` is true (`JAVA`, `NATIVE`, `ANR`) |
| **Current failure** | A failure whose `occurred_at` is not earlier than the start of the latest `LaunchAppCommand` |
| **Launch** | The launch procedure of [§2.2](#22-the-launch-procedure): force stop, start, wait for a stable screen |
| **Signal** | A trigger that is not a domain event (interrupt, port error, limit reached). Written in *italics* in the tables |

All commands go through a single executor, one at a time ([domain model §3.5](06-domain-model.md#35-commandringbuffer-crashevent-and-crashgroup)). The state machine consumes events one at a time from the event loop, which is also the only place that changes `SessionContext`.

---

## 2. States

### 2.1 Which states exist

| State | `--blind`, M3 (reduced) | `--blind`, M4 and later | LLM navigation, M5 and later |
|---|---|---|---|
| `BOOTSTRAP` | yes | yes | yes |
| `INFILTRATING` | no | no | yes |
| `EXPLORING` | no | no | yes |
| `STRESSING` | yes (Intent fuzzing only) | yes (all vectors of the profile) | yes |
| `RECOVERING` | yes | yes | yes |
| `TEARDOWN` | yes | yes | yes |

- The intensity profile selects vectors and the default duration, never states ([ADR-0004](adr/0004-intensity-and-navigation-axes.md), [ADR-0022](adr/0022-chaos-vectors-per-intensity.md)).
- The M3 subset is the one in the [work plan](01-work-plan.md#m3--blind-end-to-end): `BOOTSTRAP`, `STRESSING`, `RECOVERING`, `TEARDOWN`.
- The hash-guided random exploration of M4 is not `EXPLORING`: it is how `STRESSING` reaches screens without a model. `INFILTRATING` and `EXPLORING` mean model-driven navigation and arrive in M5.

### 2.2 The launch procedure

`BOOTSTRAP` and `RECOVERING` are the only states that start the app, and both do it this way:

1. execute `StopAppCommand`;
2. execute `LaunchAppCommand`;
3. for a relaunch, publish `AppRestarted(reason, attempt)`;
4. wait for whichever comes first: a current failure, or the end of the settle window ([§4](#4-stable-screen)).

| Outcome | Condition |
|---|---|
| **stable** | the window ended with no current failure and `is_running` is true |
| **crashed** | a current failure arrived |
| **not running** | the window ended with no failure and `is_running` is false |
| **failed** | one of the two commands failed |

The force stop is unconditional, also for the first launch. It is required after a crash: the system can keep the dead process behind its error dialog, and a plain start is then delivered to it and no process starts (S-01, `am start -S`). For the first launch it guarantees a cold start even when the app was already open (`-p` mode).

### 2.3 Entry and exit actions

| State | On entry | While in the state | On exit |
|---|---|---|---|
| `BOOTSTRAP` | start the total clock | install (`--apk`) or `fetch_artifact` (`-p`); `analyze`; record the device state that may later be changed; measure the offset between device and host clocks; open the `CrashWatch`; publish `SessionStarted`; launch | on a stable screen: fix `setup_time`, start the active clock |
| `INFILTRATING` | capture the screen | ask the navigator how to get past onboarding, policies and login, with the `auth_onboarding` and `navigation_trap` playbooks and credential placeholders; execute; update the graph; publish `StateChanged` | drop the commands of the last decision not yet executed |
| `EXPLORING` | capture the screen | ask the navigator for the next step; execute; update the graph; publish `StateChanged` | same as `INFILTRATING` |
| `STRESSING` | pick the vectors that apply (screen-bound ones for the current screen, screen-independent ones such as Intent fuzzing) | run the deterministic vectors through the executor, seeded from `Seed.derive(vector)`; no model calls | keep each vector's position, so it resumes where it stopped |
| `RECOVERING` | stop issuing commands; cancel a pending navigator call; wait for the command in flight; stop the active clock | collect evidence; if limits allow, launch | on a stable screen: start or restart the active clock (the first time, also fix `setup_time`); not after the final cold start |
| `TEARDOWN` | stop issuing commands; cancel vectors and the navigator; stop the active clock | the steps of [§5.7](#57-teardown) | publish `SessionEnded` |

Rules for the states:

- **Order in `BOOTSTRAP`.** `CrashSentinel.open` returns only once capture is active, so it comes before the first launch and no startup crash can be missed. The watch yields only events that happen after it was opened, never the old content of the log buffer.
- **Preconditions.** Validating the configuration and choosing the device happen before the state machine exists, because `SessionContext` already needs a `DeviceInfo`.
- **Navigator commands.** Only input commands are accepted from the navigator: tap, long press, swipe, text input and back. The model reads text written by the app under test, so it must not be able to send Intents, change the device or clear data.
- **Evidence before force stop.** Everything that must be read while the failed process or its dialog still exists (ANR report; screenshot from M6, never of a sensitive screen, [ADR-0021](adr/0021-masking-known-secrets.md)) is read before the next launch.
- **`INFILTRATING` as pass-through.** After every relaunch in LLM mode the app is back at its first screen, so the machine returns to `INFILTRATING`. If that screen is no barrier (a persisted login), it moves on at once, without a model call.

---

## 3. Transitions

"Record" means: build a `CrashOccurrence` with its facts and history and add it to its `CrashGroup`. It happens for **every** `CrashDetected` in every state, before any transition is chosen.

| # | From | Event / guard | To | Action |
|---|---|---|---|---|
| T1 | initial | *session created* | `BOOTSTRAP` | entry actions |
| T2 | `BOOTSTRAP` | *stable* and `navigation` is `BLIND` | `STRESSING` | start active clock |
| T3 | `BOOTSTRAP` | *stable* and `navigation` is `LLM` | `INFILTRATING` | start active clock |
| T4 | `BOOTSTRAP` | `CrashDetected`, current failure | `RECOVERING` | record; count a failed launch; still setup time |
| T5 | `BOOTSTRAP` | *launch not running or failed* | `RECOVERING` | count a failed launch |
| T6 | `INFILTRATING` | *screen is not a barrier* | `EXPLORING` | — |
| T7 | `INFILTRATING` | *infiltration limit reached, or empty decision* | `EXPLORING` | note that the barrier was not passed |
| T8 | `EXPLORING` | `StateChanged` to a barrier screen, limit not reached | `INFILTRATING` | — |
| T9 | `EXPLORING` | `StateChanged` to a screen with unstressed targets, *exploration step limit*, or *empty decision* with vectors left | `STRESSING` | — |
| T10 | `STRESSING` | *vectors for this screen spent*, navigator available | `EXPLORING` | mark the screen as stressed |
| T11 | `INFILTRATING`, `EXPLORING` | *navigator failure limit reached*, it had answered before | `STRESSING` | degrade to deterministic chaos for the rest of the session |
| T12 | `INFILTRATING`, `EXPLORING` | *navigator failure limit reached*, it never answered | `TEARDOWN` | reason `ERROR` |
| T13 | active | `CrashDetected`, current failure | `RECOVERING` | record; reason `AFTER_CRASH`, or `AFTER_HANG` for an ANR |
| T14 | active | *the app is no longer in the foreground* (M4 and later) | `RECOVERING` | reason `LEFT_APP` |
| T15 | `STRESSING` | *a vector requests a restart* | `RECOVERING` | reason `PLANNED`; no occurrence |
| T16 | `RECOVERING` | *stable*, not the final cold start, `BLIND` or degraded | `STRESSING` | reset the failed-launch count |
| T17 | `RECOVERING` | *stable*, not the final cold start, LLM available | `INFILTRATING` | reset the failed-launch count |
| T18 | `RECOVERING` | current failure or *launch not running or failed*, limits not reached | `RECOVERING` | record if there is a failure; launch again |
| T19 | `RECOVERING` | `in_crash_loop` (unless T27 applies), or *failed-launch limit reached* | `TEARDOWN` | reason `CRASH_LOOP` |
| T20 | active | *nothing left to try* | `RECOVERING` | start the final cold start ([§5.9](#59-final-cold-start)); pending reason `EXHAUSTED` |
| T21 | active, `RECOVERING` | `SessionTimeout` | `RECOVERING` | start the final cold start; pending reason `TIMEOUT` |
| T22 | any but `TEARDOWN` | *interrupt* (Ctrl-C, `SIGTERM`, `SIGHUP`) | `TEARDOWN` | reason `INTERRUPTED` |
| T23 | any but `TEARDOWN` | *`DeviceUnavailable` or another unrecoverable error* | `TEARDOWN` | reason `ERROR` |
| T24 | `TEARDOWN` | `SessionEnded` published | final | present the summary |
| T25 | any | `CrashDetected` that is not a current failure (`NON_FATAL`, `STRICT_MODE`, or older than the latest launch), or any `CrashDetected` in `TEARDOWN` | same | record only |
| T26 | any | `CommandExecuted` | same | append to the history |
| T27 | `RECOVERING` | `in_crash_loop`, `--wipe`, first crash loop of the session (M7) | `RECOVERING` | clear the app data; launch again |
| T28 | `RECOVERING` | *stable*, during the final cold start | `TEARDOWN` | the pending reason |

When several triggers are pending, the order is: record crashes, then interrupt, unrecoverable error, crash loop or recovery limit, timeout, current failure, normal progression. A failure and a timeout together therefore record the crash and go to the final cold start, and the session ends with `TIMEOUT`.

"Nothing left to try" means: in `--blind`, every vector is spent; in LLM mode, the navigator proposes nothing, the graph has no untried action and no screen is left to stress.

### 3.1 Diagram

```mermaid
stateDiagram-v2
    [*] --> BOOTSTRAP

    BOOTSTRAP --> STRESSING: stable, blind
    BOOTSTRAP --> INFILTRATING: stable, LLM
    BOOTSTRAP --> RECOVERING: launch did not reach a stable screen

    INFILTRATING --> EXPLORING: no barrier, or limit
    INFILTRATING --> STRESSING: navigator degraded
    EXPLORING --> INFILTRATING: barrier screen
    EXPLORING --> STRESSING: targets found, or navigator degraded
    STRESSING --> EXPLORING: screen spent, LLM

    INFILTRATING --> RECOVERING: failure, app left, or final cold start
    EXPLORING --> RECOVERING: failure, app left, or final cold start
    STRESSING --> RECOVERING: failure, app left, planned or final restart

    RECOVERING --> RECOVERING: relaunch failed, within limits
    RECOVERING --> INFILTRATING: stable, LLM
    RECOVERING --> STRESSING: stable, blind or degraded

    BOOTSTRAP --> TEARDOWN: interrupt or error
    INFILTRATING --> TEARDOWN: interrupt or error
    EXPLORING --> TEARDOWN: interrupt or error
    STRESSING --> TEARDOWN: interrupt or error
    RECOVERING --> TEARDOWN: crash loop, final start done, interrupt, error

    TEARDOWN --> [*]: SessionEnded
```

In M3 only the arrows between `BOOTSTRAP`, `STRESSING`, `RECOVERING` and `TEARDOWN` exist, and "app left" is not detected yet.

---

## 4. Stable screen

[ADR-0020](adr/0020-crash-classification-rules.md) defines a startup crash as one that happens after a plain launch and **before a stable screen**, and leaves the pre-M4 signal open. In M3 there is no `UIAdapter`; the only inputs are the crash stream, `is_running` and time.

### 4.1 Definition for M3

Every launch `k` has an optional instant `stable_at(k)`:

> `stable_at(k)` is the end of a **settle window** of 5 s, counted from the moment `LaunchAppCommand` finished, provided that no current failure arrived during the window and `is_running` is true at its end.

- No input is sent before `stable_at(k)`.
- The wait is a bounded wait on the crash stream, with one `is_running` call at the end: no polling and no sleep loop (specification §4.C).
- The window leaves a wide margin over the times seen in S-01 between the launch command and a detected startup crash (maximum 0.91 s on Android 16 and 0.55 s on Android 10, emulators only). A slow physical device was checked in M3 (M3-12): on a Samsung A50 (Android 11) crashes were detected 0.9 to 1.7 s after their trigger, so the window stays 5 s. The system's first-frame report (`am start -W`, SM-1) was evaluated there too: it answered `ok` once for an activity that crashed and did not answer within 20 s in the four tries after it, so it is not used to judge a screen stable.

### 4.2 Facts derived from it

A crash is **blamed** on one command of `history.until(c.occurred_at)` ([ADR-0062](adr/0062-crash-attribution-and-reissue.md)): the most recent Intent since the latest launch, within the settle window, whose component the stack names; else the last command that is neither a force stop nor a refused Intent. `trigger` ([ADR-0020](adr/0020-crash-classification-rules.md)) is read from it.

Let `c` be a failure and `k` the launch that `c` is blamed on; `c` is *launch-only* when such a launch exists.

| Fact | Rule |
|---|---|
| `during_startup` | `c` is launch-only, and `stable_at(k)` is absent or later than `c.occurred_at` |
| `in_crash_loop` | `c` is launch-only for launch `k`, and launch `k-1` also had a launch-only failure |

- Both use the time the crash **happened**, not the time it was detected, so a late report is classified correctly even if input has already been sent.
- If a failure arrives while `LaunchAppCommand` is still running, the facts are computed after the command has finished and is in the history.
- A process started by an Intent, or restored by `ForegroundAppCommand` after a kill, is not blamed on a launch, so it is never a startup.
- The application keeps one small record per launch (sequence, `stable_at`, whether it had a launch-only failure), because the ring buffer can drop old commands.
- Both rules depend on converting device timestamps to host time, so `BOOTSTRAP` measures the offset between the two clocks. S-01 did not verify the conversion; M3-12 did, on a phone whose clock was 1.8 s ahead: converted crash times fell between the command that caused the crash and the arrival of the event (SM-12).

### 4.3 From M4

The definition of the facts does not change; only `stable_at` improves: it becomes the instant at which `wait_until_idle` returns true and a capture succeeds, with the settle window as the fallback when no capture is possible (custom-drawn screens, endless animations).

Known limit of both versions: an app that fails in background initialization after `stable_at` is classified as a user-flow crash (HIGH) instead of a startup crash (CRITICAL). The crash is still reported.

---

## 5. Error behavior

### 5.1 Crash in each state

| State | Failure | Non-fatal or StrictMode |
|---|---|---|
| `BOOTSTRAP` | after the launch: record, `RECOVERING` (setup time). Before the launch (a leftover instance): record only, the launch force-stops it anyway | record |
| `INFILTRATING`, `EXPLORING` | record, cancel the navigator call, discard the rest of the decision, `RECOVERING` | record |
| `STRESSING` | record, stop the vectors, `RECOVERING` | record |
| `RECOVERING` | current: record, count, relaunch or give up (T18, T19). Older than the latest launch: record only | record |
| `TEARDOWN` | record only, never relaunch | record |

- A late report about a process that has already been replaced never causes a second recovery: only current failures do.
- What was sent after the command `c` is blamed on may have reached a dead process. A vector sends it again after recovery, with no limit on how often: the blamed command is not sent again, so the pass moves on. When no component matched, the range starts after the earliest Intent of the interval before `c` and goes out with the interval between all Intents ([ADR-0062](adr/0062-crash-attribution-and-reissue.md)).
- A command that was followed by a failure is not offered to the navigator again from the same screen.
- Process deaths requested by a command (stop, kill, clear data, permission revocation) are not yielded by the watch and never enter `RECOVERING`.

### 5.2 Crash loop and recovery limit

Two independent limits end a session that can no longer drive the app. Both end with `EndReason.CRASH_LOOP`, described in the domain model as "the app can no longer be restarted" ([ADR-0024](adr/0024-session-end-rules-and-exit-codes.md)). Every failure counts, ANRs included (SM-3).

| Limit | Counts | Threshold |
|---|---|---|
| **Crash loop** ([ADR-0020](adr/0020-crash-classification-rules.md)) | consecutive launches with a launch-only failure | 2 |
| **Recovery limit** | consecutive launches that did not reach a stable screen, for any reason (crash, process gone, command failed) | 3 |

**Interaction with the force stop.** Every relaunch is `StopAppCommand` then `LaunchAppCommand`. The stop is part of the relaunch, not input: it does not break the "two consecutive launches with no other input" of ADR-0020. It is an expected death, so it produces no crash event. The loop counts launches, not events: two events from one launch (for example two processes) count once. Without the force stop, the second start could be swallowed by the error dialog and the loop would look like a silent failure to start.

Crashes that need input never trigger these limits, however often they happen: they are findings, and the session is bounded by time ([§6](#6-timing-rules)).

**BOOT-01 walkthrough** (M5):

1. In `EXPLORING` the navigator saves the setting. Nothing crashes yet.
2. The next relaunch exposes it: after another crash, after a planned restart, or at the latest in the [final cold start](#59-final-cold-start).
3. The launch fails before a stable screen: `during_startup`, CRITICAL. `RECOVERING` force-stops and launches again (T18).
4. That launch fails too: `in_crash_loop`. The session ends with `CRASH_LOOP` (T19).

The app's data stays corrupted on the device. Bombarda does not clear data unless asked ([risk R-07](04-risks.md)); the summary must say that the app may no longer start. With `--wipe` (M7) `RECOVERING` executes `ClearAppDataCommand` before the launch after a severe crash, and the first crash loop of a session no longer ends it: the data is cleared and the session goes on (T27). The next loop ends it. What counts as severe is defined with M7-5; clearing after the first startup crash can keep a loop from being confirmed.

### 5.3 Crash stream end or gap

The end of the log stream is a normal event (S-01: `logcat` exits with status 255 and nothing on stderr). It is handled **inside the `CrashWatch` adapter** and causes no state transition.

1. **Restart** the stream from the timestamp of the last line read (`-T`). S-01 recovered this way a crash that happened with no reader attached.
2. **De-duplicate** what the restart replays, by kind, process, PID and device timestamp.
3. **Report the gap**: its start (last line read), its end (first line after the restart) and how many crashes were recovered after the restart, from the replayed logs, from system records or from `exit-info` (ADR-0050). The application publishes `CrashStreamGap`.
4. **Reconcile** with what the system registered: `am_crash` and `am_anr` in the `events` buffer, and `exit-info` where it exists (Android 11 and later, S-03). A system record with no matching report becomes a `CrashEvent` with source `SYSTEM_EVENT` and no stack.
5. If the stream cannot be restarted (3 consecutive attempts), raise `DeviceUnavailable` (T23).

Reconciliation with `events` is needed **all the time**, not only after a gap: under log flood S-01 saw 14 of 20 Java traces on Android 16 and 4 of 20 on Android 10, while `events` held every `am_crash`. A system record still unmatched after a short grace period (2 s) is yielded as a stackless crash. For a native crash the PID in `am_crash` belongs to the system server (S-01), so matching uses process name and time.

A gap long enough to overwrite the device buffer was not verified, so the report lists every gap: crashes may be missing from it. How a stackless crash is grouped is defined in the [domain model §2.5](06-domain-model.md#25-stack-traces-and-crash-signature).

### 5.4 Device disconnection

| Case | Behavior |
|---|---|
| The log stream drops but the device answers | §5.3, no transition |
| `DeviceUnavailable` from any port or from `CrashWatch.events()` | `TEARDOWN`, reason `ERROR` (T23), with a partial report of what was collected |
| Restore not possible in `TEARDOWN` | the restore record is kept on the host, the user is told what is still changed, and the next run or `doctor` repairs it |

The session does not wait for the device to come back ([ADR-0024](adr/0024-session-end-rules-and-exit-codes.md)). Physical USB disconnection, Wi-Fi adb and reboot were not tested in S-01.

### 5.5 Other port errors and LLM failure

| Error | Behavior |
|---|---|
| Install or `AnalysisFailed` in `BOOTSTRAP` | `TEARDOWN`, `ERROR` |
| One failed command (`CommandFailed`, or a `FAILED` result) | keep it in the history as failed, continue |
| 5 consecutive failed commands outside a launch | `TEARDOWN`, `ERROR` (what counts: [ADR-0056](adr/0056-session-orchestrator-rules.md)) |
| `UnsupportedCommand` | disable the vector that needs it, note it in the summary |
| `CaptureFailed` (M4 and later) | retry once; then treat the screen as unreadable: back in navigation, screen-independent vectors in `STRESSING` |
| Opaque screen (M4 and later; [ADR-0025](adr/0025-ui-tree-rules.md)) | the screen has no state hash and is not a graph node, so it is not counted as visited and publishes no `StateChanged`. In LLM mode a vision-capable model gets a screenshot, never of a sensitive screen ([ADR-0016](adr/0016-llm-input-text-first.md), [ADR-0021](adr/0021-masking-known-secrets.md)); otherwise only screen-independent vectors and coordinate-based input run in `STRESSING`. An empty `WebView` is dumped again before the screen is judged |
| `NavigationFailed` or navigator timeout (60 s) | stay in the state and ask again; the adapter owns network retries (M5-2) |
| 3 consecutive navigator failures, model answered before | T11: continue without the model. The summary warns that the run was degraded and from when; the exit code follows the findings |
| 3 consecutive navigator failures, model never answered | T12: end with `ERROR`. A wrong key or endpoint must not turn into a silent `--blind` run |

An empty decision is not a failure: it means "nothing useful to do here". A pending navigator call is cancelled by any transition out of the state.

### 5.6 Session timeout

The application publishes `SessionTimeout` when the active clock reaches `active_duration`. The clock covers active time only ([ADR-0010](adr/0010-session-duration.md), [§6](#6-timing-rules)). No further vector or navigation command is issued and a pending navigator call is cancelled; the command in flight is allowed to finish, so `active_elapsed` exceeds the budget by at most one command. The [final cold start](#59-final-cold-start) follows.

### 5.7 TEARDOWN

`TEARDOWN` runs once, whatever the reason. Each step has its own timeout; a failing step is reported and never skips the following ones.

1. **Restore** the device, in reverse order of the changes: proxy, network, permissions, rotation (M4-7, M7-4); later app pinning. What the UI dump agent left on the device is removed too (M4; spike S-07: an agent file, and an input method installed by some text commands).
2. **Force-stop** the app, to leave no error dialog or crash loop on screen.
3. **Close** the `CrashWatch` and record what it still yields.
4. Collect end-of-session evidence (from M6).
5. Publish `SessionEnded(reason, setup_time, active_time, total_time)`.

**Proxy restore** (`--polite`, M7; S-06):

- Before setting the proxy, save the previous value and **record on the host that a proxy was set**. The record is written first: the setting survives reboots and the death of Bombarda, and some HTTP clients lose the network while it is left behind.
- To restore: write the previous value; if there was none, `settings put global http_proxy :0`, then delete `http_proxy`, `global_http_proxy_host`, `global_http_proxy_port`, `global_http_proxy_exclusion_list` and `global_proxy_pac_url`. `settings delete global http_proxy` alone does **not** remove the proxy.
- Remove the `adb reverse` mapping. Delete the host record only after the restore succeeded.
- On an emulator started by Bombarda with `-http-proxy` ([ADR-0023](adr/0023-polite-best-effort.md)) no device setting is changed, so there is no device setting to restore on that route (S-06).

The same write-ahead record covers every other device setting that is changed (network, permissions, rotation).

**Exit codes** with `--ci` ([ADR-0024](adr/0024-session-end-rules-and-exit-codes.md)):

| Code | When |
|---|---|
| `0` | no crash or ANR, and the run is not inconclusive |
| `1` | at least one crash or ANR |
| `2` | reason `ERROR`, or a configuration error before the session starts |
| `3` | inconclusive — the session ended before using its active-time budget for a reason other than a finding, an error, a signal or `EXHAUSTED` with at least one executed command; an `EXHAUSTED` session with none is inconclusive (for example: the app never reaches a stable screen, the session ends as `CRASH_LOOP` with no crash or ANR recorded, or the recovery allowance is exhausted). The report states the reason; on Android 11+ it includes the process exit reason from `exit-info`. |
| `128 + n` | reason `INTERRUPTED` by signal `n`: `SIGHUP` 129, `SIGINT` 130, `SIGTERM` 143 |

When several codes could apply, the order is: signal, error, findings, inconclusive, `0`. So `3` applies only without a crash or ANR. A session ending as `EXHAUSTED` (every available vector and target tried before the budget is used) is a completed run: it exits `0` or `1` by its findings, never `3`, unless it executed no command at all ([ADR-0026](adr/0026-sessions-with-nothing-to-try.md)): with no target and no applicable vector, or an unreadable first screen, it is inconclusive and exits `3`. A command counts when a vector or the navigator issued it in an active state; the stop and launch of the launch procedure, the final cold start and the restores do not. Code `3` also covers a `CRASH_LOOP` found by the final cold start, and a session that used up its recovery allowance and ends on `TIMEOUT`, since part of its budget went to recovery instead of testing. The exit reason is read from `exit-info` (S-03) when there is a record of it, not counting those left by Bombarda's own force stops.

### 5.8 Ctrl-C and termination signals

- The first interrupt (`SIGINT` from Ctrl-C, `SIGTERM` or `SIGHUP`), in any state, cancels the current activity and enters `TEARDOWN` with `INTERRUPTED` (T22). In `RECOVERING` there is no relaunch.
- The process exits only after `TEARDOWN`, with 128 plus the number of the first signal (§5.7). The application keeps that number: `EndReason` does not carry it.
- Blocking adapter calls already running in a thread cannot be cancelled ([ADR-0008](adr/0008-async-core-thread-bridged-adapters.md)): `TEARDOWN` waits for them up to the step timeout. Programs are ended ([ADR-0053](adr/0053-how-programs-are-run-and-stopped.md)) and adb socket calls are shut down ([ADR-0058](adr/0058-wiring-the-blind-session.md)).
- Restore steps are shielded from cancellation. A second interrupt skips optional steps (evidence collection), never the restore.
- During `BOOTSTRAP` only what had already been changed is restored.
- If the process is killed outright, the host record lets the next run or `doctor` repair the device.

### 5.9 Final cold start

A session that would end with `TIMEOUT` or `EXHAUSTED` first checks that the app still starts ([ADR-0024](adr/0024-session-end-rules-and-exit-codes.md)). This exposes state corrupted during the run, as in BOOT-01.

1. In `RECOVERING`, with no command being sent, drain the crash stream for 2 s, so the last commands can still be reported; those crashes are recorded only. An ANR that is still building up at that point is missed.
2. Launch once ([§2.2](#22-the-launch-procedure)), with reason `PLANNED`.
3. Stable: `TEARDOWN` with the pending reason (T28).
4. Not stable: the ordinary rules apply (T18, T19, T27). The next launch confirms a loop, and the session then ends with `CRASH_LOOP` instead.

The final cold start is outside `--duration` and does not draw on the recovery allowance. If the budget expires during a recovery, the launch in progress serves as the final one. An interrupt or an error goes straight to `TEARDOWN`.

---

## 6. Timing rules

| State | Counts toward `--duration` | Reported as |
|---|---|---|
| `BOOTSTRAP`, and any `RECOVERING` before the first stable screen | no | setup time |
| `INFILTRATING` | yes, including waits for the model and its retries | active time |
| `EXPLORING` | yes, including waits for the model and its retries | active time |
| `STRESSING` | yes, including pauses inside vectors | active time |
| `RECOVERING` after the first stable screen | no, up to a **recovery allowance** equal to `--duration`; beyond it, yes | total time (active time once past the allowance) |
| Final cold start (in `RECOVERING`) | no, and not drawn from the allowance | total time |
| `TEARDOWN` | no | total time |

- `setup_time` runs from the start of `BOOTSTRAP` to the first stable screen. If there is none, it runs to `TEARDOWN` and `active_time` is zero.
- `total_time` runs to the publication of `SessionEnded`, so it includes teardown. The three figures are those of [ADR-0010](adr/0010-session-duration.md).
- [ADR-0024](adr/0024-session-end-rules-and-exit-codes.md) amends ADR-0010 with the allowance, which keeps the chaos budget of a crashy app intact while bounding the run: without it, an app that fails on every command, at about 5 s per recovery, would turn a 3-minute run into hours. A run that uses up the allowance is inconclusive unless it has findings or ends as `EXHAUSTED` with at least one executed command ([§5.7](#57-teardown)).
- Durations come from a monotonic clock, injected so that tests can control it.

---

## 7. Invariants and testability

### 7.1 Invariants

| # | Invariant |
|---|---|
| V-1 | The machine is in exactly one state and moves only along the transitions of §3 |
| V-2 | Every session that enters `BOOTSTRAP` enters `TEARDOWN` exactly once and publishes `SessionEnded` exactly once; nothing leaves `TEARDOWN` except to the end |
| V-3 | The `CrashWatch` is open before the first `LaunchAppCommand` and closed in `TEARDOWN` |
| V-4 | Only `BOOTSTRAP` and `RECOVERING` issue `LaunchAppCommand`, each time immediately after `StopAppCommand` |
| V-5 | Every `CrashDetected` becomes exactly one `CrashOccurrence`, in every state |
| V-6 | In `RECOVERING` the only commands are stop, launch and clear data; in `TEARDOWN`, only restores and stop |
| V-7 | A failure older than the latest launch never causes a transition |
| V-8 | `active_elapsed` does not advance in `BOOTSTRAP` or `TEARDOWN` and exceeds `active_duration` by at most one command |
| V-9 | In `--blind` no model is called and `INFILTRATING` and `EXPLORING` are never entered |
| V-10 | No command other than an input command comes from the navigator |
| V-11 | Every device setting change is in the host record before it is applied, and leaves it only after being restored |
| V-12 | A session ends with `TIMEOUT` or `EXHAUSTED` only after the final cold start |

### 7.2 Fakes

Application tests are asynchronous unit tests with fake ports ([ADR-0019](adr/0019-testing-strategy.md)): no device, no model, no real waiting.

| Fake | Must be able to |
|---|---|
| `DeviceDriver` | record commands; fail or raise `DeviceUnavailable` on a chosen one; model a dead process that ignores a start without a stop |
| `CrashSentinel` / `CrashWatch` | push events with a chosen `occurred_at`, late and out of order; raise `DeviceUnavailable` |
| `StaticAnalyzer` | return fixed `AppMetadata` or raise `AnalysisFailed` |
| `UIAdapter`, `NavigatorPort` (M4, M5) | return scripted screens and decisions; fail, hang or return forbidden commands |
| Clock (application interface) | advance virtual time for the settle window, the budget and the timeouts |
| Restore store (application interface) | keep the record across two sessions, to test repair after a killed run |

### 7.3 Minimum scenarios

| Scenario | Expected |
|---|---|
| Stable launch, vectors spent | `BOOTSTRAP → STRESSING → RECOVERING → TEARDOWN`, `EXHAUSTED`; exit code `0` or `1` by its findings, also before the budget is spent |
| Stable launch, no target and no applicable vector (or an unreadable first screen), no command executed | `EXHAUSTED` after the final cold start; exit code `3` without a crash or ANR, `1` with one |
| Failure 1 s after the first two launches | two CRITICAL occurrences, `in_crash_loop`, `CRASH_LOOP`, active time zero, exit code `1` |
| Failure at launch, then a stable launch | one startup occurrence, session continues |
| Failure on an Intent | `RECOVERING` and back, not a startup, MEDIUM |
| Startup failure delivered after the first input command | still `during_startup` |
| Late event from the previous process during recovery | recorded, no extra relaunch |
| Process gone with no event, three times | `CRASH_LOOP`; exit code `3` if no crash or ANR was recorded |
| Recovery allowance used up, no crash or ANR | `TIMEOUT`, exit code `3` |
| `NON_FATAL` during `STRESSING` | recorded, no transition |
| Each of the three signals, in each state | `TEARDOWN`, restores run, `INTERRUPTED`, exit code 128 + signal |
| `DeviceUnavailable` while a setting is changed | `ERROR`, host record kept |
| Budget expires during a navigator call | call cancelled, final cold start, `TIMEOUT` |
| Final cold start fails, and so does the next launch | `CRASH_LOOP`, not `TIMEOUT` |
| Two crash loops with `--wipe` (M7) | data cleared after the first, `CRASH_LOOP` at the second |
| Navigator fails 3 times, before and after a success | `ERROR`, respectively degraded to `STRESSING` |

### 7.4 Parameters

The crash loop threshold, the recovery limit and the allowance are decided ([ADR-0020](adr/0020-crash-classification-rules.md), [ADR-0024](adr/0024-session-end-rules-and-exit-codes.md)). The other values are initial application defaults, injected so that tests and later tuning can change them.

| Parameter | Value |
|---|---|
| Settle window (§4) | 5 s |
| Interval between two Intents to one component | 1 s |
| Crash loop threshold | 2 launches |
| Recovery limit | 3 launches |
| Recovery allowance | equal to `--duration` |
| Stream restart attempts; `events` grace period | 3; 2 s |
| Consecutive failed commands | 5 |
| Navigator timeout; consecutive failures | 60 s, configurable per model; 3. S-09: a text model took about 2 s per step, a local vision model a median of 22 s and up to 125 s per screenshot |
| Infiltration limit | one third of `--duration` (tuned in M5, SM-8) |
| Exploration step limit before stressing | 10 steps (tuned in M5, SM-8) |
| Drain before the final cold start; `TEARDOWN` step timeout | 2 s; 10 s |

---

## 8. Impact on later work

| Milestone | From this document |
|---|---|
| M3 | reduced machine; launch procedure; settle window; crash loop and recovery limit; final cold start; clock offset; stream restart, gap report and `events` reconciliation in the sentinel |
| M4 | `stable_at` from `UIAdapter`; foreground detection (T14); host restore record and device restore (M4-7) |
| M5 | `INFILTRATING`, `EXPLORING`, navigator failure handling, input-only commands |
| M6 | exit codes with `--ci` (M6-7) |
| M7 | proxy restore, `--wipe` in `RECOVERING` and on a crash loop, pause on overheating (stops the active clock) |

---

## 9. Inconsistencies and decisions

### 9.1 Inconsistencies

Items since fixed in the domain model, and the BOOT-01 gap now covered by the final cold start, are removed; identifiers are not reused.

| # | Source | Inconsistency | Needed change |
|---|---|---|---|
| I-1 | Specification §4.B | The six states are shown as one linear chain. In practice they loop, `--blind` skips two of them and the interrupt reaches `TEARDOWN` from anywhere | none: this document is the reference |
| I-5 | Domain model §5 | Missing for this design: a query for the foreground app (`LEFT_APP`), a device clock query (SM-12; `DeviceDriver.device_time`, [ADR-0056](adr/0056-session-orchestrator-rules.md)), the process exit reason (inconclusive runs), a restore record, proxy changes (§5.2 lists only rotation, network and permissions) | add with the slices that need them |
| I-6 | Domain model §2.1 | `SessionConfig` has no `--wipe` and no field for the settle window | add `wipe` in M7; keep limits as application defaults |
| I-7 | Domain model §5.2 | `NavigationDecision` cannot say that a barrier has been passed | the application classifies screens through the `SkillLoader` (SM-8) |
| I-8 | Domain model §4 | `SessionStarted` requires `AppMetadata`, so a session that fails earlier ends without having started | accept: `SessionEnded` alone is valid |
| I-9 | Domain model §5.1 | `execute` returns a `FAILED` result and there is also a `CommandFailed` exception | say which one is used when: a raised `CommandFailed` counts toward the limit of §5.5, a `FAILED` result of an intent is a refusal and does not ([ADR-0056](adr/0056-session-orchestrator-rules.md)) |
| I-11 | [ADR-0010](adr/0010-session-duration.md) | Relaunches during the session are neither setup, teardown, exploration nor chaos | resolved by [ADR-0024](adr/0024-session-end-rules-and-exit-codes.md) |
| I-12 | [ADR-0020](adr/0020-crash-classification-rules.md) | "Two consecutive launches crash": the text does not say whether an ANR counts | it does (SM-3) |
| I-14 | Specification §2.B | Post-login emulator snapshots for restore after crashes are not part of this design | revisit with S-08 (M5) |
| I-15 | Specification §3.B (`--ci`) | The exit code is defined only for found crashes; a run that failed, was interrupted or never exercised the app would pass | clarified by [ADR-0024](adr/0024-session-end-rules-and-exit-codes.md) |

### 9.2 Decisions

All proposals were accepted by the maintainer.

| # | Decision | Recorded in |
|---|---|---|
| SM-1 | Before M4 a screen is stable after a 5 s settle window; measured on a physical device in M3-12: the window stays and `am start -W` is not used | §4 |
| SM-2 | Recovery is outside `--duration` up to an allowance equal to it, then counts | [ADR-0024](adr/0024-session-end-rules-and-exit-codes.md), §6 |
| SM-3 | ANRs count toward the crash loop and the recovery limit, like every failure | §5.2 |
| SM-4 | 3 consecutive launches without a stable screen end the session with `CRASH_LOOP` | [ADR-0024](adr/0024-session-end-rules-and-exit-codes.md), §5.2 |
| SM-5 | A session ending on time or exhaustion makes one final cold start, outside the budget | [ADR-0024](adr/0024-session-end-rules-and-exit-codes.md), §5.9 |
| SM-6 | Device loss ends the session with a partial report | [ADR-0024](adr/0024-session-end-rules-and-exit-codes.md), §5.4 |
| SM-7 | Exit codes `0` no findings, `1` findings, `2` tool or configuration error, `3` inconclusive, `128 + signal` when interrupted; an `EXHAUSTED` session is a completed run unless it executed no command; a degraded run exits by its findings and prints a warning | [ADR-0024](adr/0024-session-end-rules-and-exit-codes.md), [ADR-0026](adr/0026-sessions-with-nothing-to-try.md), §5.7 |
| SM-8 | Barrier screens are recognized by the screen type chosen by the `SkillLoader`; the infiltration and exploration limits are tuned in M5 | §7.4 |
| SM-9 | The orchestrator owns the current state; a `PhaseChanged` event announces changes | §1; [domain model §4](06-domain-model.md#4-domain-events) |
| SM-10 | Stream gaps are reported by `CrashWatch` as `CrashStreamGap`; `stack` is optional for crashes known only from the system; a stackless group merges into a traced one of the same error type only when they match in time | [domain model](06-domain-model.md) §2.5, §3.5, §4, §5.1 |
| SM-11 | With `--wipe`, clearing data breaks a crash loop once per session | [ADR-0024](adr/0024-session-end-rules-and-exit-codes.md), §5.2 |
| SM-12 | The device clock offset is measured in `BOOTSTRAP`; the conversion was verified on a physical device in M3-12 | §4.2 |
