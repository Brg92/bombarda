# ADR-0003 — No iOS placeholder files until Phase 2

- **Status:** Accepted
- **Date:** 2026-12-07
- **Originating open decision:** D-11

## Context
The repository structure in §7 of the specification includes an `infrastructure/platforms/ios/` package with five empty modules (`factory.py`, `driver.py`, `ui_adapter.py`, `static_mapper.py`, `sentinel.py`). §6 lists the iOS libraries as "prepared" and §3 offers `--platform` "prepared for `ios`". The intent is to show that iOS can be added later without rewriting the core (§1, Phase 2).

Empty modules do not prove that intent: they hold no contract, are never executed, are excluded from coverage and invite a guess at the iOS API before anyone has used it. The work plan already lists iOS as out of scope for v0.1 with no placeholder files.

## Options considered
1. **Placeholders as in the specification** — the structure is visible from day one; but the files carry no behavior, drift silently from the ports and add iOS dependencies nobody uses.
2. **No iOS files; extensibility proven by the ports** — nothing to maintain until Phase 2; the abstraction is validated by a second, real implementation of the ports (a fake platform used in tests) instead of by empty files.

## Decision
No iOS modules or dependencies are created before Phase 2; platform independence is guaranteed by platform-agnostic ports, the `PlatformFactory` abstraction and a fake platform implementation exercised by the test suite.

## Consequences
- **Deviation from the specification:** §7 (`platforms/ios/` package), §6 (iOS libraries are not declared in `pyproject.toml`) and §3 (`--platform` accepts only `android` in v0.1; any other value fails with a clear "not supported yet" message).
- Domain ports must not expose Android-specific types (no ADB serials, Intents or logcat lines in signatures): Android concepts stay inside the Android adapters. This is checked in review and by the architecture test.
- Each port gets a reusable contract test suite; the fake platform and the Android adapters must both pass it, and a future iOS adapter will reuse it unchanged.
- The `ios/` package and its dependencies are created when Phase 2 starts, through a dedicated ADR that revisits the port contracts with real iOS constraints.
