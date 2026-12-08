# ADR-0016 — LLM input: UI tree text first, screenshot as fallback

- **Status:** Accepted
- **Amended by:** ADR-0025
- **Date:** 2026-12-08
- **Originating open decision:** D-15

## Context
To decide the next action, the LLM needs to perceive the screen: either the pruned UI tree as text, or a screenshot, which requires a vision-capable model. Views and Compose produce rich trees; Flutter, games, canvas and some WebViews produce nearly empty ones.

## Options considered
1. **Text by default, screenshot as automatic fallback** — cheap, works with small local models, covers Flutter and canvas when needed.
2. **Always text and screenshot** — maximum information, but much higher cost and latency per step and excludes models without vision.
3. **Text only** — blind on Flutter and games, which are common among quickly generated apps.

## Decision
The navigator sends the pruned UI tree as text; it adds a screenshot only when the tree is uninformative (few interactive nodes, or a detected Flutter/game/canvas stack) and the configured model supports vision.

## Consequences
- **Condition:** the "uninformative" threshold is set after spike S-07 measures tree quality per UI stack.
- Without a vision-capable model, Bombarda warns and continues with deterministic chaos only on that screen.
- Screenshots fall under the redaction warning of ADR-0013.
