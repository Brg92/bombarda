# ADR-0001 — Clean Architecture built in vertical slices

- **Status:** Accepted
- **Date:** 2026-12-07
- **Originating open decision:** — (derived from comparing §4 and §9 of the specification)

## Context
The specification establishes a 4-circle Clean / Hexagonal Architecture with numerous patterns (Abstract Factory, Strategy, State, Command, Observer, Chain of Responsibility). Roadmap §9 builds it in horizontal layers (first the whole domain, then the whole CLI, etc.), postponing the first end-to-end run until the end.

## Options considered
1. **Horizontal layers (original roadmap)** — complete architecture right away; risk of wrong abstractions and no real feedback until the end of the project.
2. **Vertical slices** — every milestone produces a working command; ports and patterns are introduced when a slice requires them; early feedback from the real device.

## Decision
The target architecture of the specification is kept in full, but it is built **in vertical slices**: `doctor`/`list` → end-to-end `--blind` → UI chaos → AI navigation → forensics/report → hardening.

## Consequences
- The first useful MVP is `--blind`, with no dependency on an LLM.
- Some ports will be adjusted as new slices arrive: accepted, because the domain is small and covered by tests.
- The Dependency Rule is non-negotiable from the very first commit (enforced by an architecture test).
