# ADR-0022 — Chaos vectors per intensity profile

- **Status:** Accepted
- **Amended by:** ADR-0051
- **Date:** 2026-12-08
- **Originating open decision:** D-22

## Context
ADR-0004 makes the intensity profile choose the enabled chaos vectors but does not list them. §3.A of the specification gives `light` "basic malformed input and rotations" and names Intent bombardment under `--maxima` and `--blind`. After ADR-0004, `light --blind` would then have no Intent fuzzing, which is the only vector available when `--blind` first works (M3).

## Options considered
1. **`light` includes non-destructive Intent fuzzing** — every combination of the two axes has something to do; `light` goes slightly beyond the specification.
2. **`light` as in the specification** — literal, but a `light --blind` run in M3 does nothing.

## Decision
The enabled chaos vectors are:

| Vector | `light` | `maxima` |
|---|---|---|
| Input fuzzing | yes | yes |
| Rotation | yes | yes |
| Intent fuzzing, non-destructive | yes | yes |
| Intent fuzzing, full | no | yes |
| Network cuts | no | yes |
| Permission revocation | no | yes |
| Process kill | no | yes |
| Concurrency hammer | no | yes |

## Consequences
- Amends ADR-0004: the intensity axis now has defined vector sets. The navigation axis does not change them.
- **Deviation from the specification:** §3.A (`light` also runs non-destructive Intent fuzzing).
- The boundary between non-destructive and full Intent fuzzing is not fixed here: it is defined with `intent_fuzzer` (M3-6), in [ADR-0051](0051-intent-fuzzer-rules.md).
- End-to-end tests for catalog entries that need a `maxima`-only vector (for example RACE-01 or PERM-01) must run with `--maxima`.
