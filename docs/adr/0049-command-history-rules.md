# ADR-0049 — Command history rules

- **Status:** Accepted
- **Date:** 2026-12-19
- **Originating open decision:** D-47

## Context
The report guarantees replay: the executed commands and the seed are the reproduction steps ([ADR-0011](0011-replay-and-rerun.md)). The domain model (§3.5) designs `ExecutedCommand` and a frozen `CommandRingBuffer` of capacity `SessionConfig.history_size`, from which every crash takes `until(crash.occurred_at)`; the state machine appends to it on every `CommandExecuted` (T26) and keeps a failed command in it.

Some rules are not stated there and later slices depend on them. The session loop (M3-8) appends and builds crash occurrences, which carry `history_truncated`; the report (M6) prints the history. The host clock can step back during a session (NTP), and the replay steps need a format before anything writes them.

`ExecutedCommand.state_before` holds a `StateHash`, which arrives in M4, and [ADR-0029](0029-session-context-grows-with-the-slices.md) forbids placeholder types.

## Options considered
1. **Order of the entries:** (a) by sequence only, times free; (b) by sequence and by non-decreasing `started_at`. (b) would end a session with an `InvariantViolation` for a clock adjustment.
2. **Truncation:** (a) the buffer says it has dropped entries, and the occurrence copies that at snapshot time; (b) compute, for each crash, whether a dropped entry started before it. (b) needs the times of dropped entries, which the buffer no longer has.
3. **Replay format:** (a) a pure record of an executed command now, next to the record of a command; (b) leave it to the report in M6. (b) lets the slice that writes files fix a format that belongs to the type.

## Decision
The history is ordered by sequence alone, exposes a truncation flag, and an executed command has a pure, strict record of its own (options 1a, 2a and 3a).

**a. Names.** The entry is `ExecutedCommand`, as in the domain model, and lives with `CommandRingBuffer` in `domain/command_history.py`. `command_record.py` keeps the serialization.

**b. `state_before`.** Left out until M4, which adds it with `StateHash` and a `None` default.

**c. Invariants.** An `ExecutedCommand` has `sequence >= 0`, `started_at` and `finished_at` timezone-aware in UTC, and `finished_at >= started_at`. A `CommandRingBuffer` has `capacity >= 1`, at most `capacity` entries, strictly increasing sequences, `dropped >= 0`, and no `dropped > 0` without entries. Gaps in the sequence are allowed: the executor numbers commands, not the buffer. `append` rejects an entry whose sequence is not greater than that of the last one; capacity 1 keeps the last entry, so this holds after a drop too. **Times are not ordered between entries**; `until(instant)` scans every entry and rejects an instant that is not timezone-aware UTC.

**d. Immutability.** The buffer is frozen and holds a tuple; `append` returns a new buffer, and `SessionContext.history` is reassigned. `CommandRingBuffer.empty(capacity)` builds the first one. `SessionContext` checks that `history.capacity == config.history_size`.

**e. Truncation.** `truncated` is true when `dropped > 0`. No other snapshot method exists: the buffer is an immutable value.

**f. Record.** `executed_to_record` and `executed_from_record` in `command_record.py` write and read a mapping with `entry_version`, `sequence`, `command` (the record of the command, with its own `schema_version`), `started_at`, `finished_at`, `status` (the value of `CommandStatus`) and `detail` (already masked, or `None`). Times are written with microseconds and the `+00:00` offset, as `2026-12-19T10:00:00.000000+00:00`, and reading accepts only that form, so the round trip is exact. Reading is strict, as for commands. **`entry_version` and `schema_version` move independently**: a change to the format of a command bumps only the latter.

## Consequences
- M3-8 appends to the history on T26, from the event loop only, and publishes `CommandExecuted`. It decides the `history_truncated` of a `CrashOccurrence` from `truncated` at the time it takes `until(c.occurred_at)`.
- `truncated` can overstate: the dropped entries may all have started before the commands that matter for a crash. The report says the history "may be partial" (I-8).
- A history whose times are out of order is possible after a clock step; the sequence still gives the true order, and replay follows it.
- `state_before` arrives in M4 with `StateHash`; the change is additive, and `entry_version` is bumped if the record carries it.
- M6 only encodes the record and writes it.
- Each append copies up to `capacity` references. Whoever exposes `history_size` in the configuration sets an upper bound on it.
