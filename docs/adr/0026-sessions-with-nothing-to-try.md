# ADR-0026 — Sessions with nothing to try

- **Status:** Accepted
- **Date:** 2026-12-09
- **Originating open decision:** D-25

## Context
[ADR-0024](0024-session-end-rules-and-exit-codes.md) says that a session ending as `EXHAUSTED` (every available vector and target tried before the budget is used) is a completed run: it exits `0` or `1` by its findings, never `3`. Its review ([state machine](../07-state-machine.md)) left one case open: a session that finds nothing to try at all is also `EXHAUSTED`, so with `--ci` it exits `0` although the app was never exercised. Two situations lead there:
- no target and no applicable vector: in `--blind`, an app with no reachable entry point that the enabled vectors can use, or a vector set that does not apply to the app;
- an unreadable first screen: the first capture fails or the screen is opaque ([ADR-0025](0025-ui-tree-rules.md)), and no screen-independent vector applies.

A CI job that passes in these cases reports a result nobody has observed.

## Options considered
1. **A session that ends `EXHAUSTED` with zero executed commands is inconclusive (exit `3`); any other `EXHAUSTED` session stays a completed run** — a run that exercised nothing cannot pass; a short run that did exercise the app still can. It needs a definition of "executed command".
2. **Keep ADR-0024 as written** — nothing new to define, but a run that never touched the app exits `0`.
3. **Every `EXHAUSTED` session is inconclusive** — simple, but it contradicts ADR-0024 for a `--blind` run that tried every vector and legitimately finished early.

## Decision
A session that ends with reason `EXHAUSTED` and has executed no command is inconclusive and, with `--ci`, exits `3`. Any other `EXHAUSTED` session is a completed run and exits `0` or `1` by its findings.

- **Executed command:** a command issued by a chaos vector or by the navigator in an active state (`INFILTRATING`, `EXPLORING`, `STRESSING`) and run by the executor. The stop and launch commands of the launch procedure, the final cold start and the restores of `TEARDOWN` do not count.
- **Order of codes:** unchanged, signal, error, findings, inconclusive, `0`. A crash recorded during the launches, for example a startup crash, is a finding and the session exits `1`; `3` applies only without a crash or ANR.
- **Report:** states the reason, "nothing was exercised", with the cause that applies: no target, no applicable vector, or an unreadable first screen.
- **Final cold start:** unchanged. The session still checks that the app starts before it ends.

## Consequences
- Amends ADR-0024: its sentence on `EXHAUSTED` and the description of code `3` gain this case. The rest of ADR-0024 stands.
- Closes the open doubt of the review of the state machine: a session that barely exercised the app no longer exits `0`; one that tried a single command still can.
- The threshold is "zero", not "few": how little testing makes a run worthless is not decided here.
- The state machine and the backlog (M6-7) follow this ADR; the domain model is unchanged, because `EndReason.EXHAUSTED` stays and the exit code is derived by the application.
