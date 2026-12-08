# ADR-0004 — Intensity and navigation as independent axes

- **Status:** Accepted
- **Amended by:** ADR-0022
- **Date:** 2026-12-08
- **Originating open decision:** D-05

## Context
§3.A of the specification presents three profiles — `light`, `--maxima`, `--blind` — as if they were mutually exclusive, and §4 maps them to three strategies (`LightStrategy`, `MaximaStrategy`, `BlindStrategy`). The flags, however, are independent booleans, so `bombarda -b -m` is valid input with undefined behavior, and the duration of `--blind` is not specified.

## Options considered
1. **Mutually exclusive profiles** — matches the specification literally; `-b -m` is rejected. Loses a useful case: a full 30-minute chaos session with no LLM, offline and free (a nightly CI run).
2. **Two orthogonal axes** — *intensity* (`light` / `maxima`: duration and enabled chaos vectors) and *navigation* (LLM / `--blind`). All four combinations are meaningful.

## Decision
A session is configured by two independent axes: an **intensity profile** (`light` by default, `maxima` with `-m`) and a **navigation mode** (LLM by default, none with `--blind`); `--blind` inherits the duration of the selected intensity profile.

| | LLM navigation | `--blind` |
|---|---|---|
| **light** | quick check (3 min) | offline quick check (3 min) |
| **maxima** | full audit (30 min) | full chaos without LLM, e.g. nightly CI (30 min) |

## Consequences
- **Deviation from the specification:** §3.A (profiles are no longer exclusive) and §4 (the three strategies become two composable concepts: `IntensityProfile` × `NavigationMode`).
- The application layer composes the two axes instead of selecting one of three classes; adding a new intensity level or navigation mode does not multiply classes.
- CLI help and README must present the two axes explicitly.
