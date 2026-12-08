# ADR-0025 — UI tree rules

- **Status:** Accepted
- **Date:** 2026-12-08
- **Originating open decision:** D-24

## Context
[ADR-0016](0016-llm-input-text-first.md) adds a screenshot when the UI tree is "uninformative" (few interactive nodes, or a detected Flutter/game/canvas stack) and left the threshold to spike S-07. [ADR-0021](0021-masking-known-secrets.md) requires captured text to be masked with the configured secret values. The [S-07 outcome](../05-spikes.md#s-07--ui-tree), measured on an Android 16 emulator, shows that:
- Flutter with semantics gives a usable tree, and a count of interactive nodes does not separate usable screens from opaque ones;
- the first dump of a WebView after a launch holds only the empty `WebView` node, even after a wait;
- all screens with an empty tree share one state hash;
- the same screen hashes differently with `uiautomator dump` and with uiautomator2;
- some password nodes expose their value in clear in the dump.

## Options considered
1. **Judge the tree itself, and mask in the adapter whatever the dump shows** — follows what S-07 measured and covers every UI stack; the thresholds are fitted on few screens, and the adapter has to dump some screens twice.
2. **Keep the ADR-0016 trigger and rely on the dump to mask passwords** — nothing new to build, but usable Flutter screens would get a screenshot, some opaque screens would get none, and password values would leak.

## Decision
The pruned tree alone decides whether a screen is opaque, WebView dumps and visited states follow the rules below, a session uses one dump source, and the adapter never keeps the text of a password node.

**Uninformative tree.** This replaces the ADR-0016 trigger "few interactive nodes, or a detected Flutter/game/canvas stack". A pruned tree is uninformative when either:
1. it has no actionable node (clickable, long-clickable, checkable or text input; scroll containers do not count) **and** no label (the WebView document title does not count); or
2. one visible leaf with no text, description or hint, other than a text input, covers 50% or more of the app window.

A `WebView` without children is dumped again before the tree is judged.

**WebView and visited states.**
- The first WebView dump after a launch is never hashed nor sent to a model.
- Opaque screens (uninformative tree) do not count as one visited state.

**Dump source.** A session uses one dump source from start to end.

**Passwords and captured text.**
- The adapter always discards the `text` of a password node.
- Configured secret values are masked in all other text.
- Raw hierarchy XML is captured text: before it is logged or stored, the `text` of every password node is removed and configured secret values are masked ([ADR-0021](0021-masking-known-secrets.md)). This also covers the last typed character that Views can show in clear (spike S-07).

## Consequences
- Amends [ADR-0016](0016-llm-input-text-first.md): the UI stack no longer triggers the screenshot fallback. The need for a vision-capable model and the behavior without one are unchanged.
- Amends [ADR-0021](0021-masking-known-secrets.md): matching configured values is not enough for password nodes, whose text is dropped whatever it holds.
- A revealed password field can lose its password attribute (Views, Flutter). Only the match on configured values covers it then, so a value that is not configured, or not shown verbatim, is not masked.
- Golden samples and tests are per dump source. Which source is used is not decided here.
- The state hash of the [domain model](../06-domain-model.md) has to account for opaque screens and for the first WebView dump.
- The thresholds were fitted on the screens they were measured on; revisit them with other apps, devices and Android versions.
