# ADR-0012 — One device per session in v0.1

- **Status:** Accepted
- **Date:** 2026-12-08
- **Originating open decision:** D-09

## Context
With several devices or emulators connected, Bombarda could test the same app on all of them at once, for example across Android versions.

## Options considered
1. **One device per session in v0.1** — selected with `--device` or interactively; parallelism deferred to v0.2. Running several processes covers the need meanwhile.
2. **Parallel devices in v0.1** — useful, but multiplies concerns (interleaved logs, merged reports, multi-device dashboard, host resources, concurrent LLM costs) and delays the first MVP.

## Decision
Each session targets exactly one device; parallel multi-device sessions are planned for v0.2.

## Consequences
- The architecture stays ready for parallelism: no global singletons, all session state in an injected `SessionContext`, stateless ports.
- With several devices connected and no `--device`, Bombarda asks interactively, or fails with a clear message in `--ci` mode.
