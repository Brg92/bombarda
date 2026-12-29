# ADR-0064 — The window and the order in which the two signals of a crash are merged

- **Status:** Accepted
- **Date:** 2026-12-29
- **Originating open decision:** D-62

## Context
[ADR-0050](0050-crash-sentinel-rules.md) merges the log report and the system record of a crash when their device times are at most 1 s apart. On a Samsung A50 (Android 11) the gap of a native crash reached 0.85 s ([ADR-0061](0061-blind-end-to-end-test.md)) and, under load, 0.95 s ([ADR-0062](0062-crash-attribution-and-reissue.md)). In the first pass of M3-10 on that phone one `SIGSEGV` was reported as two crashes. Its two events came 3.7 and 3.8 s after the tap, about the 2 s grace later than the single events of the later taps, so both signals were seen and neither matched the other. A gap above 1 s is the likely cause. It is not established: the event log was not kept and the double report did not happen again. A crash counted twice breaks the exit criterion of M3.

A wider window also lets the signals of two crashes of one process fit each other. The merger compared a new signal with the ones still waiting and only then with the crashes already returned alone. With a 3 s window and two native crashes 2 s apart, whose records come 2.9 s after their reports, the late record of the first crash was taken by the report of the second, and two crashes came out as three.

## Options considered
**Window:**
1. A window for each kind: 1 s for Java, 3 s for native and ANR.
2. 2 s for native only: less margin on a phone about twice as slow as the emulators.
3. One wider window for all kinds: it can merge two Java crashes, and INT-04 crashes twice 1 s apart.

**Which signal is taken when more than one can be:**
1. The closest in time. With records that run late, the record of a crash is nearer to the report of the next one than to its own: crashes at 10 and 12 s, the first record at 11.5 s.
2. The oldest still waiting, then the oldest returned alone: the order that counts two crashes as three.
3. The oldest of both together.

## Decision
A window for each kind, and a signal goes to the oldest counterpart it can have, waiting or already returned alone.

- **Window.** The device times of a report and a record are at most **1 s** apart for a Java crash and at most **3 s** apart for a native crash or an ANR. This applies to the match and to the late counterpart that is dropped.
- **Order.** A new report or record is compared with the counterparts still waiting and with the crashes returned without one, and takes the **oldest** in device time. An older crash returned alone absorbs it, else it merges with the waiting signal. Each source arrives in the order of its times, so when nothing is lost each signal meets its own. This holds for **every kind**, Java and ANR too.
- The grace stays 2 s. A second signal that arrives after it, with a device time inside the window, is dropped: the count is right and the event keeps only what the first signal held, so a record that came first leaves it without a stack.

This amends [ADR-0050](0050-crash-sentinel-rules.md) a: its window, and "oldest first", which now spans the crashes returned alone.

## Consequences
- Two crashes of one process closer than the window stay two when both signals of each arrive, which a property test checks.
- **Known limit, a lost signal.** When the report of a crash is lost and the next crash of the same process follows within the window, the report of the second is taken as the late one of the first if it arrives before its own record, and is dropped. The count is still right, and the second crash has no stack. A lost record can likewise pair the first report with the second record. The order applies to every kind, but the limit needs two crashes that the PID does not tell apart: a native record carries none, while the two signals of a Java crash and of an ANR carry the PID of the application, which differs after a restart. Log flood makes lost reports realistic ([S-01](../05-spikes.md#s-01--asynchronous-logcat)).
- A record lost by one native crash and a report lost by another of the same process, within 3 s of each other, count as one crash. Before, this needed them to be 1 s apart.
- **Not verified on a device.** The double report was never reproduced. The check on the A50 is part of the M3 exit tests.
