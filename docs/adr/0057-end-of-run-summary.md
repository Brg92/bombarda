# ADR-0057 — End-of-run summary

- **Status:** Accepted
- **Date:** 2026-12-20
- **Originating open decision:** D-55

## Context
The state machine ends a session with T24, "present the summary" ([07-state-machine.md](../07-state-machine.md)). The work plan calls it a "Rich summary at end of run, with active, setup and total time" ([ADR-0010](0010-session-duration.md)), and the backlog adds the seed. M3-9 builds the text; M3-8b wires it into `run`, and the saved report of M6 holds the full detail. Several points are open:

- `rich` is not a dependency, and [ADR-0038](0038-list-emulator-start-and-signals.md) e chose plain text for `list` and left Rich "with the terminal dashboard". The specification names Rich only as the stack and for the animations that `--ci` disables.
- `SessionContext.crashes` does not exist yet (M3-8a adds it, [ADR-0048](0048-crash-signature-rules.md) "Deferred to M3-8"), and groups are final only at the end of the session. ADR-0048 calls the summary a "live consumer"; it runs after T24, on final groups.
- `CrashGroup.severity` arrives with M3-8a, which merges first.
- The state machine wants an `UnsupportedCommand` noted in the summary, and the orchestrator is to say which intents it skipped for lack of budget. Neither is modelled yet.
- A message, a raw report or a stack path can carry the app's data; the summary is printed in CI logs.

## Options considered
1. **Plain text, one item per line, from final groups passed by the caller** — stable for logs and tests, nothing in app-chosen text can be read as markup; no tables or colour until the dashboard.
2. **Rich now** — tables and colour; a new dependency, markup to escape in every outside string, and output that changes with the terminal.
3. **Read the groups from `SessionContext.crashes`** — one argument fewer; it ties the renderer to a field still being designed and to groups that may be rebuilt.

## Decision
Option 1.

- **a. Plain text on standard output**, no colour and no new dependency. Every piece of outside text goes through `one_line` ([ADR-0038](0038-list-emulator-start-and-signals.md)). This departs from the wording of the backlog and the work plan, not from the specification.
- **b. A pure function** `render_run_summary(context, ended, *, groups, gaps) -> str` in `bombarda.cli.render`. It reads domain values only: no I/O, no clock, no environment. `groups` are the final groups and `gaps` the `CrashStreamGap` events of the session.
- **c. Content, in this order, one item per line:** why the session ended; the three durations ([ADR-0010](0010-session-duration.md)) in whole seconds, rounded down; the commands executed, `len(entries) + dropped` ([ADR-0049](0049-command-history-rules.md)); the totals of the findings, in distinct findings (one for each group) and occurrences, failures by kind and LOW findings apart ([ADR-0020](0020-crash-classification-rules.md)); one line for each group, failures first then LOW, with its kind, its error type and the number of its occurrences, the same columns for a LOW finding, the package when it is not the target and the top frame of its signature (or a note that only system records know it); the notes that apply (a crash loop may have left the app unable to start, [§5.2](../07-state-machine.md#52-crash-loop-and-recovery-limit); capture gaps, [§5.3](../07-state-machine.md#53-crash-stream-end-or-gap); an interrupted or failed session shows the findings up to that point); the seed, always the last line. The labels of the header lines share one column, as in `summarize`; the end reason, which is longer, is on its line without it, and so are the notes. Messages, raw reports, stack paths and instants of the device clock are never printed: the saved report of M6 holds them.
- **d. Severity** is `CrashGroup.severity`, shown and used for the order once M3-8a adds it. The renderer never derives it from the kind.
- **e. Skipped intents and disabled vectors** are not in this summary: M3-8a decides how it records them, and the follow-up is on the M3-8b backlog line.
- **f. The seed ends the summary**; the repeat line stays with `run` ([ADR-0043](0043-interactive-target-selection.md) f).
- **g. Nothing is wrapped or cut**, as in `list`.

## Consequences
- M3-8b calls the renderer after `SessionEnded` and prints the result on standard output; it chooses what to pass as `groups` and `gaps`.
- The saved report of M6 carries what the summary leaves out: messages, raw reports, the history and the instants.
- The terminal dashboard of a later milestone may restyle the summary; the text stays the contract for `--ci` logs.
- The summary of a session whose app crashed in `BOOTSTRAP` has no package; the renderer accepts `context.app` as `None`.
- ADR-0048's line about the summary as a "live consumer" no longer describes it: the summary runs on final groups. Its decision text is not edited.
- The first summary misses the disabled vectors and the skipped intents until M3-8b adds them.
