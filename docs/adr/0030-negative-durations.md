# ADR-0030 — Negative durations are refused

- **Status:** Accepted
- **Date:** 2026-12-10
- **Originating open decision:** D-28

## Context
Five fields of the domain hold a duration that the application computes while a session runs:

| Object | Fields |
|---|---|
| `SessionTimeout` | `active_elapsed` |
| `SessionEnded` | `setup_time`, `active_time`, `total_time` |
| `SessionContext` | `active_elapsed` |

The [domain model](../06-domain-model.md#4-domain-events) states only `total_time >= setup_time + active_time`, so a negative duration is accepted. None of these values is user input: they are computed by the orchestrator, and a negative one would be a defect in Bombarda.

## Options considered
1. **(a) Keep as is** — nothing to change; but a defect in the time accounting goes unnoticed until it shows up in a summary or a report, far from its cause.
2. **(b) Reject negative values on every duration field** — the defect surfaces where the object is built, like the other invariants of the domain; but `SessionContext` is mutable, so a check made when it is built does not cover later assignments.

## Decision
Every duration field listed above refuses a negative value with `InvariantViolation`, and zero is allowed (option b).

## Consequences
- A negative duration fails when the event or the context is built.
- `total_time >= setup_time + active_time` stays. With non-negative parts it already implies a non-negative total, which is still checked on its own so that the error names the actual problem.
- `SessionContext` is validated only when it is built. It has no setter or attribute hook, so later updates such as `context.active_elapsed += ...` are not checked: they are owned by the orchestrator (M3), which must keep the duration non-negative. An event built from the context checks the value again.
