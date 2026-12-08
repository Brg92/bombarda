# ADR-0011 — Reproducibility means replay, not rerun

- **Status:** Accepted
- **Date:** 2026-12-08
- **Originating open decision:** D-08

## Context
The specification promises reproducible crashes through `--seed` (deterministic chaos) and a ring buffer of executed commands. LLM responses are not deterministic: a second session with the same seed may explore the app differently and never reach the same crash.

## Options considered
1. **Distinguish replay from rerun** — *replay* re-executes the recorded commands exactly, without the LLM, and is what the report guarantees; *rerun* starts a new session with the same seed, where chaos repeats but LLM exploration may differ.
2. **Make the LLM deterministic** — temperature 0 and response caching; not guaranteed across providers, complex, and adds nothing to replay since the crash depends on executed commands, not on how they were chosen.

## Decision
The report guarantees **replay**: the ring buffer of executed commands, with the seed, are the reproduction steps; a rerun with the same seed is documented as not guaranteed to reach the same crash.

## Consequences
- Commands are serializable domain objects; secrets appear only as placeholders (see ADR-0014), so reports are safe to share.
- The ring buffer must hold enough commands before a crash to make replay meaningful; its size is configurable.
- A `bombarda replay <report>` subcommand is planned for v0.2.
