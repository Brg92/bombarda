# ADR-0057 — End-of-run summary

- **Status:** Accepted
- **Date:** 2026-12-20
- **Originating open decision:** D-55

## Context
The state machine ends a session with T24, "present the summary" ([07-state-machine.md](../07-state-machine.md)). The work plan calls it a "Rich summary at end of run, with active, setup and total time" ([ADR-0010](0010-session-duration.md)), and the backlog adds the seed. M3-9 builds the text; M3-8b wires it into `run`, and the saved report of M6 holds the full detail. Several points are open:

- `rich` is not a dependency, and [ADR-0038](0038-list-emulator-start-and-signals.md) e chose plain text for `list` and left Rich "with the terminal dashboard". The specification names Rich only as the stack and for the animations that `--ci` disables.
- The findings are `SessionContext.crashes`, built once when the session ends ([ADR-0056](0056-session-orchestrator-rules.md)); grouping can fail, and then the crashes are only in `SessionContext.occurrences`. [ADR-0048](0048-crash-signature-rules.md) calls the summary a "live consumer"; it runs after T24, on final groups.
- What the context does not hold (the commands the vectors issued, their coverage, the vectors left out, refused intents, the error) is in the `SessionOutcome` of ADR-0056.
- A message, a raw report or a stack path can carry the app's data; the summary is printed in CI logs.

## Options considered
1. **Plain text, one item per line, from the domain and application values of the session** — stable for logs and tests, nothing in app-chosen text can be read as markup; no tables or colour until the dashboard.
2. **Rich now** — tables and colour; a new dependency, markup to escape in every outside string, and output that changes with the terminal.

## Decision
Option 1.

- **a. Plain text on standard output**, no colour and no new dependency. Every piece of outside text goes through `one_line` ([ADR-0038](0038-list-emulator-start-and-signals.md)). This departs from the wording of the backlog and the work plan, not from the specification.
- **b. A pure function** `render_run_summary(context, ended, outcome) -> str` in `bombarda.cli.render`. It reads those values only: no I/O, no clock, no environment. The findings and the capture gaps are `context.crashes` and `context.gaps`; the end reason and the durations are those of `ended`, which is not checked against `outcome` at run time.
- **c. Content, in this order, one item per line:** why the session ended; the three durations ([ADR-0010](0010-session-duration.md)) in whole seconds, rounded down; the commands executed, `outcome.executed_commands`, which counts what the vectors issued in `STRESSING` and not the launches or the recovery ([ADR-0026](0026-sessions-with-nothing-to-try.md)); the totals of the findings, in distinct findings (one for each group) and occurrences, failures by kind and LOW findings apart ([ADR-0020](0020-crash-classification-rules.md)); one line for each group, failures first then LOW, with its severity, kind, error type and number of occurrences, the package when it is not the target and the top frame of its signature (or a note that only system records know it); then, each only when it applies:
  - a note for a crash loop (the app may no longer start, [§5.2](../07-state-machine.md#52-crash-loop-and-recovery-limit)), an interrupted or a failed session (the findings stop there), the error of a failed session, and a used-up recovery allowance (the run is inconclusive);
  - the capture gaps ([§5.3](../07-state-machine.md#53-crash-stream-end-or-gap));
  - `Coverage:` how far each vector got, `Not available yet:` the vectors of the profile that do not exist yet (every `light` run of M3 shows it, which says that the run was partial), `Disabled:` the vectors stopped by an unsupported command, and `Refused intents:` with those to services, since a high count says that the pass tested little;
  - the seed, always the last line.

  The labels of the header lines share one column, as in `summarize`; the end reason, which is longer, is on its line without it, and so are the notes. When the grouping failed (`crashes` is empty and `occurrences` is not) the totals say how many crashes were recorded, failures and LOW, and that they were not grouped, and never that none was found. Messages, raw reports, stack paths and instants of the device clock are never printed: the saved report of M6 holds them.
- **d. Severity** is `CrashGroup.severity`, shown at the start of each finding line. Inside each block findings are ordered by severity, worst first, then by first occurrence, then by digest. The renderer never derives it from the kind.
- **e. The device clock offset** and its uncertainty are not printed: they are diagnostics, for the saved report of M6.
- **f. The seed ends the summary**; the repeat line stays with `run` ([ADR-0043](0043-interactive-target-selection.md) f).
- **g. Nothing is wrapped or cut**, as in `list`.

## Consequences
- M3-8b calls the renderer after `SessionEnded` and prints the result on standard output.
- The saved report of M6 carries what the summary leaves out: messages, raw reports, the history, the instants and the clock offset.
- The terminal dashboard of a later milestone may restyle the summary; the text stays the contract for `--ci` logs.
- The summary of a session whose app crashed in `BOOTSTRAP` has no package; the renderer accepts `context.app` as `None`.
- ADR-0048's line about the summary as a "live consumer" no longer describes it: the summary runs on final groups. Its decision text is not edited.
- ADR-0056 says that the summary does not print the refused intents yet; this decision prints them. Its decision text is not edited.
