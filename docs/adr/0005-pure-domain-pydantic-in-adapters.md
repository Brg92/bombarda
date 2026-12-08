# ADR-0005 — Pure domain model, Pydantic only in adapters

- **Status:** Accepted
- **Date:** 2026-12-08
- **Originating open decision:** D-02

## Context
The specification contradicts itself: §4.A requires a domain with zero imports of external libraries, while §4.C says the navigator returns "typed commands via Pydantic", and those commands (`ActionCommand` and subtypes) are domain entities.

## Options considered
1. **Pure domain** — entities and value objects are `@dataclass(frozen=True)` from the standard library with their own validation; Pydantic is used only at the boundaries (LLM output parsing, configuration loading), and adapters map Pydantic models to domain types. Keeps the Dependency Rule absolute and the domain independent of Pydantic's major-version migrations; costs an explicit mapping in two adapters.
2. **Pydantic as the single exception in the domain** — less code, free validation; but the rule becomes "no dependencies except one", the architecture test needs an exemption and the core is coupled to an external library.

## Decision
The domain uses only the standard library (`dataclasses`, `enum`, `typing`); Pydantic lives exclusively in infrastructure adapters, which map validated models to domain objects.

## Consequences
- Resolves the §4.A / §4.C contradiction in favor of §4.A; §4.C is read as "the LLM adapter validates the model output with Pydantic and returns domain commands".
- The architecture test (M1-8) allows no exceptions: the `domain` package imports nothing outside the standard library.
- Value objects validate their invariants in `__post_init__` and raise domain exceptions.
- The LLM adapter and the configuration loader each own a small mapping layer, covered by unit tests.
