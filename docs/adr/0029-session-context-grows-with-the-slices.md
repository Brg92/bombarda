# ADR-0029 — SessionContext grows with the slices

- **Status:** Accepted
- **Date:** 2026-12-09
- **Originating open decision:** D-27

## Context
The [domain model](../06-domain-model.md#36-sessioncontext) designs `SessionContext` as the one mutable aggregate that holds all session state ([ADR-0012](0012-single-device-per-session.md)). Backlog task M1-5 introduces it, but four of its fields have types that arrive with later vertical slices ([ADR-0001](0001-clean-architecture-vertical-slices.md)):

| Field | Type | Milestone of the type |
|---|---|---|
| `history` | `CommandRingBuffer` | M3 |
| `crashes` | `CrashGroup`, keyed by signature digest | M3 |
| `graph` | `NavigationGraph` | M4 |
| `screen` | `ScreenState` | M4 |

M1-5 has to decide what `SessionContext` holds before those types exist.

## Options considered
1. **Grow with the slices: M1-5 holds only the fields whose types exist** — every field is real, typed and tested when it appears, and each type is designed by the slice that uses it and can still change there. `SessionContext` changes again in M3 and M4, and until then it is not the whole aggregate of the model.
2. **Placeholder types for the missing fields** — the shape is complete from the start; but empty classes carry no invariants and no behavior, invite code that depends on a type that will change, and add dead code that the slices have to replace.
3. **Define the missing types now** — the shape is complete and final; but it pulls the design of M3 and M4 into M1, before the slices that test it, against ADR-0001.
4. **Postpone `SessionContext` to M3** — no partial aggregate; but the fields known today (identity, configuration, device, secrets, application, active time) are needed before M3, and M1-5 would not deliver what the backlog asks for.

## Decision
`SessionContext` grows with the slices (option 1): M1-5 defines it with `id`, `config`, `device`, `secrets`, `app` and `active_elapsed`, and each remaining field is added by the change that introduces its type.

- `history` and `crashes` are added in M3, with `CommandRingBuffer` and `CrashGroup`.
- `graph` and `screen` are added in M4, with `NavigationGraph` and `ScreenState`.
- No placeholder type stands in for a missing field.

## Consequences
- The domain holds no empty or provisional types, and the domain model stays the target design for the fields still to come.
- Adding a field changes the constructor of `SessionContext`. `history` has no default in the domain model and precedes `app`, which has one, so the code that builds the context passes its arguments by name.
- Until M3 and M4, "all session state lives in `SessionContext`" is true only for the state that exists so far: a slice that adds session state adds it here, not somewhere else.
- The same rule covers the two events that need those types: `CommandExecuted` arrives with `ExecutedCommand` (M3) and `StateChanged` with `StateHash` (M4).
