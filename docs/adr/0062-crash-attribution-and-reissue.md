# ADR-0062 — Which command caused a crash, and what is sent again

- **Status:** Proposed
- **Date:** 2026-12-29
- **Originating open decision:** D-60

## Context
[ADR-0061](0061-blind-end-to-end-test.md) left two known limits. A crash was blamed on the last command sent, so its trigger, severity and history could be wrong: intents go out about 64 ms apart and a crash comes later than that. Intents sent to a dying app were lost, which made the catalog run miss INT-04 on Android 10 and on a Samsung A50. Two more causes of loss were found in the code: only the commands that **finished after** the crash were sent again, and a command sent again once was never sent again, so a second crash in the same range lost what followed it.

Backlog task M3-21 asks to blame the most recent command whose component appears in the stack. That is not enough on its own: the pass sends many intents to each component, so a later intent to the same one has often gone out by the time of the crash.

**Offline model** (not a device): the 981 safe cases of the dummy app, which of them crash read from its sources, 64 ms an intent, 0.55 s to detect, 6.1 s to recover, 200 seeds, 10 minutes of wall time. "Delay" is from the intent to its crash. Each rule sends again what followed the blamed intent.

| Rule | Wrong blame at 0.25 / 0.45 / 0.7 s | Seeds missing INT-04 | Seeds missing INT-02 | Median cases reached |
|---|---|---|---|---|
| Most recent match | 43 / 69 / 81% | 37 / 102 / 124 | 3 / 0 / 0 | 622 / 938 / 981, many never run |
| Earliest match | 8 / 8 / 8% | 0 | 43 to 61 | 278 to 311 |
| Most recent match, 1 s between intents to one component | 0% | 0 | 52 to 65 | 280 to 306 |

With the last rule and 20 minutes of wall time, INT-02 is missing in 1 seed of 200. About 10 to 15% of the time is spent waiting.

**Delays in the logs of M3-10**, from the system's `START` line to the crash, activities only: Samsung A50, 96 crashes, p95 0.39 s, maximum 0.57 s (8 more are not explained by the script: in 6 a later intent's activity crashed instead of the first crashing one, and 2 look like the second crash of a restarted process); Android 10 (API 29) emulator, 38 crashes, maximum 0.11 s. The recorded runs hold no service crash; two on the Android 16 (API 36) emulator came 0.37 and 0.52 s after their intent.

## Options considered
**Which command:**
1. Most recent match by component alone: wrong too often.
2. Earliest match: blames a harmless older intent at times, and sends more again.
3. A fixed pause after every intent: refused by ADR-0061.
4. A pass where a component does not repeat: changes [ADR-0051](0051-intent-fuzzer-rules.md) and what a seed means.
5. Most recent match, with intents to one component kept apart in time.

**What is sent again after a crash no component matches:** everything after the blamed command, which is often not the cause and loses what the dying app swallowed; everything after the earliest intent of the interval, at full speed, which can repeat one crash about 15 times; or that range again with the intents apart.

## Decision
Option 5, and everything a dying app may not have run is sent again.

**a. Kept apart.** Two intents to the same component start at least `intent_interval` apart (1 s, a `SessionParameters` field, no flag). Intents to different components go out at full speed. A crash that arrives during the wait ends it. The order of the commands of a seed does not change.

**b. Which command is blamed.** A pure rule of the domain, over the history up to the crash.

- **Candidates** are the intents since the latest launch before the crash. An intent the system answered and refused is not one. An intent for which the driver raised `CommandFailed` is, since it may have arrived.
- **Match.** The most recent candidate started within the settle window whose component class owns a frame of the stack or of one of its causes, an inner class (`Foo$1`) included.
- **Fallback**, when nothing matches (no stack, a native crash, an ANR with no useful frame): the last command started before the crash that is neither a force stop nor a refused intent. A force stop cannot cause a crash. A launch can be blamed, so startup and the crash loop work as before.

**c. What is sent again.** Everything after the blamed command, in order. The rule that a command is sent again once is removed: the blamed command is not sent again and candidates start at the latest launch, so each recovery moves at least one command forward.

When nothing matched, the pass resumes after the **earliest** candidate started in the `intent_interval` before the crash, and the range from there to the last intent sent before the detection goes out with `intent_interval` between **all** intents, up to the one that follows it. A crash inside the range then has one intent in that interval, so it is blamed on it, and the pass resumes after it. So an unmatched crash repeats at most once. Then the pass is at full speed again. A cause that is itself that earliest candidate is not sent again, so it does not repeat (see the known limits).

The pass remembers its last 256 commands. A blamed command that has left the history of 100 commands cannot be matched, and the fallback applies.

**d. Facts and history.** The trigger, `during_startup` and `in_crash_loop` follow the blamed command; this amends "the last command before the crash" of [ADR-0020](0020-crash-classification-rules.md), [state machine §4.2](../07-state-machine.md) and [domain model §3.5](../06-domain-model.md). An occurrence keeps the commands up to the crash, as evidence, and the sequence of the blamed one, or none, where the reproduction steps of M6 can end.

**e. Clock.** No tolerance: a command started after the converted time of a crash is not a candidate. Each device run reports the smallest delay from a blamed intent to its crash and how many crashes appear to precede an intent to their own component.

**f. Severity.** The end-to-end test compares it with the catalog again.

**Duration of the end-to-end test:** to be decided after the run on the emulator. The default of `light` stays 3 minutes, and a default run is not expected to complete the catalog.

## Measurements
Devices: to be filled.

## Known limits
- A crash later than `intent_interval` after its intent can be blamed on a later intent to the same component.
- A component whose class the stack does not name is not matched: a method inherited from a base class, such as an inherited `onCreate`, or an activity alias. The fallback applies.
- A crash that nothing matches, caused by the first intent of its `intent_interval` (the first after a launch, for one), is not sent again and stays blamed on the last intent sent before it.
- A crash that no command causes, coming between a launch and the first intent after it, moves the pass no further; the budget ends the session.

## Consequences
- Amends [ADR-0056](0056-session-orchestrator-rules.md) (facts, re-issue), [ADR-0061](0061-blind-end-to-end-test.md) (its two known limits) and [ADR-0020](0020-crash-classification-rules.md) (which command the facts read).
- Every crashing case now costs its own recovery, so a run of a given duration reaches fewer cases than the count of M3-10, many of which never ran. Making recovery cheaper stays in M4-12.
- A native or stackless crash slows the pass for a few intents.
