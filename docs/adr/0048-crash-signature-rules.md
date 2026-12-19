# ADR-0048 — Crash signature and deduplication rules

- **Status:** Accepted
- **Date:** 2026-12-19
- **Originating open decision:** D-46

## Context
The specification puts the "stacktrace deduplication rules" in the domain (§4.1) and deduplication first in the forensic chain (§4.B). [§2.5 of the domain model](../06-domain-model.md#25-stack-traces-and-crash-signature) sketches a `CrashSignature` and seven normalization rules, and leaves open the details: which trace of a cause chain signs the crash, which rewrites remove compiler counters, which frames are the application's, how native and ANR frames are written, what a group holds, and the time window of the one merge it allows. [ADR-0020](0020-crash-classification-rules.md) and inconsistency I-12 require deduplication to group occurrences and never discard one, because a later occurrence can raise the severity.

The golden samples (`tests/golden/android/`) and the spikes add facts that the sketch did not have:
- Under log flood the system record (`am_crash`, `am_anr`) is the count and the log report is the evidence ([S-01](../05-spikes.md#s-01--asynchronous-logcat), "Under load"). A crash known only from its system record has no stack, and it must still land in the finding of the bug it belongs to.
- `am_crash` does not name the outer exception. It writes `CrashInfo.exceptionClassName`, which AOSP fills with the **deepest cause that has frames**, or the outer exception when no cause has any ([`ApplicationErrorReport.CrashInfo(Throwable)`](https://android.googlesource.com/platform/frameworks/base/+/refs/tags/android-16.0.0_r1/core/java/android/app/ApplicationErrorReport.java#357), identical at `android-10.0.0_r1`; written by `ActivityManagerService.handleApplicationCrashInner` through `EventLogTags.writeAmCrash`). The specification's "root cause" (rule 1) differs from it when the innermost cause has no frames.
- In the native dumps of the samples (`logcat/*/logcat-buffer-crash.log`, `tombstone/`, `dropbox/*/dropbox-data_app_native_crash.txt`) the crash goes through no library of the app. The application frames are managed methods inside the native backtrace: the symbol is `dev.bombarda.crashlab.MainActivity.handle$lambda$0` and the library is either `<anonymous:7c6d6d225000>` (code compiled just in time, Android 16) or `[anon:dalvik-classes3.dex extracted in memory from /data/app/…==/base.apk!classes3.dex]` (interpreted, Android 10).
- Every Java sample carries a D8 synthetic class (`MainActivity$$ExternalSyntheticLambda0`) and a Kotlin lambda method (`handle$lambda$0`).
- In the S-01 samples the log report and the system record of the same crash are less than one second apart (about 1 ms for Java, 0.3 s for native, 0.5 s for ANR), and crashes provoked in a row are 2.3 s to 2.7 s apart.

## Options considered
1. **Which trace signs the crash:** (a) the root cause, as rule 1 says; (b) the deepest trace that has frames, as `CrashInfo` does; (c) the outer trace.
2. **Compiler counters:** (a) a fixed, documented list of rewrites; (b) drop every digit from names, which merges `$1` and `$2`, two real code paths.
3. **Managed frames inside a native backtrace:** (a) owned by the application when their symbol is in an application namespace, written as that symbol; (b) owned by the library, which for a JIT frame is an address.
4. **What a group holds now:** (a) `CrashOccurrence(event, signature)`, the facts and the history added by M3-8; (b) plain `CrashEvent`s, `CrashOccurrence` introduced by M3-8; (c) the full §3.5 occurrence, with types that do not exist yet.
5. **The stackless merge:** (a) each stackless occurrence on its own, over the whole set of occurrences; (b) a whole group of stackless occurrences at once, as §2.5 of the domain model words it; (c) as each occurrence arrives, never revisited.

## Decision
A crash is signed by a pure domain function, `signature_of`, over the deepest trace that has frames, with a fixed list of rewrites; occurrences are grouped by a pure function over the whole set, and a stackless occurrence joins the one traced group it matches in time (options 1b, 2a, 3a, 4a and 5a).

**a. Which trace and which error type.** The signing trace is the deepest trace of the cause chain that has frames; if no trace has frames, it is the outer trace, and the signature has no frames (`MINIMAL`). The signature's `error_type` is the signing trace's. This is the rule of `CrashInfo` above, so a stackless crash, signed with the `error_type` of its system record, can match the traced group of the same bug. An event with no stack is signed with the event's `error_type` and no frames. `StackTrace.error_type` never carries dynamic values, as `CrashEvent.error_type` already must not.

**b. Managed frames.** A frame is written `owner.symbol`, or `owner` when there is no symbol; file, line and offset are dropped, and so is the message. These rewrites apply, in this order, to owner and symbol:

| Rewrite | Example |
|---|---|
| D8 and R8 synthetic classes lose their counter | `MainActivity$$ExternalSyntheticLambda0` → `MainActivity$$ExternalSyntheticLambda` |
| Old desugared lambdas lose their hash | `-$$Lambda$MainActivity$5PZQ6v5CQ3rT2m2Y` → `-$$Lambda$MainActivity` |
| Retrolambda counters and hidden-class suffixes go | `Foo$$Lambda$12/0x0000000801234567` → `Foo$$Lambda` |
| Kotlin lambda suffixes lose their counters | `handle$lambda$0`, `onCreate$lambda$1$0`, `onCreate$lambda-1` → `handle$lambda`, `onCreate$lambda`, `onCreate$lambda` |
| javac lambda methods lose their counter (symbol only) | `lambda$onCreate$0` → `lambda$onCreate` |
| Hexadecimal addresses lose their digits | `0x7f3a12` → `0x` |

Anonymous class numbers (`$1`, `$2`) and nest-mate accessors (`-$$Nest$mhandleReceiver`) are kept: they are stable within a build and tell code paths apart. Obfuscated names get no special treatment: they are stable within a build, and deduplication runs before retrace (specification §4.B).

**c. Application frames.** A managed frame is the application's when its owner equals one of the application namespaces (`AppMetadata.namespaces`) or starts with one followed by `.` or `$`. A native frame is the application's when its library name is one of `AppMetadata.native_libraries`, or when its symbol is a managed method in an application namespace (d). The signature keeps the first 5 application frames from the top (`FULL`); if there is none, the top 5 frames (`PARTIAL`). Both lists are arguments of `signature_of`, so the function does not depend on the static mapper (M3-1).

**d. Native crashes.** The `error_type` is the signal (`SIGSEGV`, `SIGABRT`…). A frame whose symbol is a managed method in an application namespace is written as that symbol, rewritten as in b, and its library is ignored: the same crash signs the same way whether the method was compiled just in time or interpreted. Any other frame is written `library.symbol`, where `library` is the last part of the path (install paths such as `/data/app/~~…==/` change at every install), a trailing `]` is dropped, `<anonymous:…>` becomes `<anonymous>`, and the symbol loses its `+N` suffix and is rewritten as in b. A frame with no symbol is written `library+0x<offset>`, the one discriminator left. The rules apply to the frames of a `NATIVE` event.

**e. ANR and StrictMode.** An ANR is signed with the frames of the trace the sentinel attaches, which is the main thread; `signature_of` picks no thread. Without a trace it is `MINIMAL`. A StrictMode violation is signed like a Java crash, its violation class being the error type.

**f. Signature.** `CrashSignature(kind, error_type, frames, precision)`: `error_type` is not empty, `frames` holds at most 5 non-empty strings, and `precision` is `MINIMAL` if and only if `frames` is empty. `digest` is the SHA-256, in hexadecimal, of the JSON array `[kind, error_type, [frames…]]`, which is unambiguous; precision and package are not part of it.

**g. Occurrences and groups.** `CrashOccurrence(event, signature)` carries the signature computed once, so a group can check its members and a report can show which of them were merged. `CrashGroup(signature, occurrences)` is never empty; all its occurrences have the same package; each one has the group's digest, or is a `MINIMAL` occurrence of the same kind and error type merged into a traced group; at least one has the group's digest; occurrences are ordered by time, then id, and ids are unique. It has no severity yet.

**h. Grouping.** `group_crashes(occurrences, window)` is a pure function over the whole set: the result does not depend on the order of its input. Occurrences are first grouped by package and digest. A `MINIMAL` occurrence then joins a traced group of the same package, kind and error type when that group has an occurrence at most `window` away; if more than one traced group matches, it stays in its `MINIMAL` group, never guessed. No occurrence is ever dropped. `add_occurrence(groups, occurrence, window)` rebuilds the groups from every occurrence they hold plus the new one, so it always equals `group_crashes`. The window is `STACKLESS_MERGE_WINDOW`, **30 s**: report and record are under 1 s apart in S-01, so the window is set by how far the nearest traced occurrence can be when several reports in a row are lost (about ten crashes at the S-01 pace).

**i. Where it lives.** `src/bombarda/domain/crash_signature.py` (precision, signature, `signature_of`, rewrites) and `src/bombarda/domain/crash_group.py` (occurrence, group, grouping, window). `SessionContext.crashes` is not added: it arrives with M3-8, its first consumer.

## Consequences
- **Groups are final only at session end.** A traced occurrence that arrives later can make an earlier merge ambiguous, and the rebuild then undoes it. Live consumers, such as the summary of M3-9 and the domain events, rely on occurrences and digests, not on group membership.
- **Deferred to M3-8:** `CrashOccurrence.facts`, `history` and `history_truncated`, `CrashGroup.severity` (the highest severity of its occurrences, ADR-0020) and `SessionContext.crashes`. Each field arrives with the type it holds ([ADR-0029](0029-session-context-grows-with-the-slices.md)).
- **Deduplication runs before retrace** (M6-2), on obfuscated names. With R8 repackaging, application classes can lose their namespace and the signature falls back to `PARTIAL`; R8-01 checks this in M6.
- **Known merges:** without line numbers, two bugs with the same error type in one method merge; two native bugs at the same offset of a stripped library merge; two bugs with the same error type that crash within the window, one of which never leaves a trace, merge.
- **Known splits:** a compiler pattern missing from the list of b splits a group; it never merges two bugs.
- **The window is checked** by the end-to-end test (M3-10) and FLOOD-01; ANR detection under flood was not measured in S-01.
- **What M3-4 must give:** `error_type` without dynamic values on both the event and its traces, the same name in the system record and in the log report (for a native crash the signal, not "Native crash" or "Segmentation fault"; for an ANR the same reason category); the main-thread trace for an ANR; native frames with their library path and, where the dump has one, the symbol without its `+N`. A cause printed as `... N more` may carry only part of its frames; restoring the elided frames from the enclosing trace makes rule a match `CrashInfo` exactly, and not restoring them only splits a group in the rare case of a cause whose printed frames are all elided.
- The domain model gains I-19 for the refinements of rule 1, rule 5, §3.5 and the stackless merge.
