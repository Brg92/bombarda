# ADR-0032 — Validation rules of the `run` flags

- **Status:** Accepted
- **Amended by:** ADR-0034, ADR-0039 (rule 22 no longer applies to `doctor`), ADR-0043 (a run without a target is refused outside a terminal)
- **Date:** 2026-12-10
- **Originating open decision:** D-30

## Context
§3.B of the specification lists the flags of `run`, and several ADRs restrict single values ([ADR-0003](0003-no-ios-placeholders.md), [ADR-0006](0006-toml-configuration.md), [ADR-0009](0009-package-formats.md), [ADR-0018](0018-no-default-llm.md)). Neither says what happens when two flags contradict each other, when a flag has no effect, or when a path or a number cannot be used. The CLI has to answer before it touches a device: a mistake found after installation and static analysis wastes the setup of a session, and a flag silently ignored lets the user believe it was applied.

## Options considered
1. **Refuse every contradictory or unusable input before the session starts** — mistakes surface at once with one message; more rules to document, and a harmless leftover flag in a script becomes an error.
2. **Warn and ignore** — forgiving, but warnings are easy to miss, above all in CI.
3. **Check only what the domain objects enforce** — nothing new to decide; paths and combinations fail late, inside a session.

## Decision
`run` validates every flag before doing anything else, and a rejected input prints one line and exits `2`, the code of a tool or configuration error ([ADR-0024](0024-session-end-rules-and-exit-codes.md)).

| # | Rule | Source |
|---|---|---|
| 1 | `--apk` with `--package` is an error: they are separate launch modes | new, from specification §2.A |
| 2 | Neither `--apk` nor `--package` means interactive selection | specification §2.A, §3.B |
| 3 | `--apk` accepts `.apk` and `.apks`; `.xapk`, `.apkm` and any other format fail early | specification §3.B, ADR-0009 |
| 4 | `--apk` is an existing file; the extension is not case-sensitive | new |
| 5 | `--package` is a valid package name and `--device` a valid device id | domain model |
| 6 | `--platform` is exactly `android`; anything else is not supported yet | ADR-0003 |
| 7 | `--maxima` and `--blind` combine freely | ADR-0004, ADR-0022 |
| 8 | `--duration` is a whole number of minutes, at least 1, defaulting to 3 (`light`) or 30 (`maxima`) | specification §3.B, ADR-0010, domain model |
| 9 | `--duration` is at most 1440 (24 hours) | new |
| 10 | `--seed` is in `[0, 2**63)`, random when absent | specification §3.B, domain model |
| 11 | A random seed is drawn with `secrets` and shown in the summary at the start | new |
| 12 | LLM navigation needs a non-blank model, whose format is not checked; the error names `--model`, `BOMBARDA_MODEL` and `--blind` | ADR-0018, domain model |
| 13 | `--model` takes precedence over `BOMBARDA_MODEL`; an empty variable counts as unset | new |
| 14 | `--model` or `--api-base` typed with `--blind` is an error | new |
| 15 | `BOMBARDA_MODEL` is ignored without a message with `--blind` | ADR-0018 (`--blind` always works) |
| 16 | `--api-base` is an `http` or `https` URL with a host; no message repeats it, as it may hold credentials | new |
| 17 | A `--config` given on the command line is an existing file ending in `.toml` | ADR-0006 for the format, new for the checks |
| 18 | `--mapping` is an existing file with any extension; `--source` is an existing directory | new |
| 19 | `--out` without `--save` is an error; `--out` is not an existing file, and need not exist | new |
| 20 | `--ci` without `--apk` or `--package` is an error: nothing can be asked in CI | new, consistent with ADR-0012 |
| 21 | `--no-redact` is accepted and has no effect with `--blind` or a local model | ADR-0013, new for `--blind` |
| 22 | While `run`, `doctor` and `list` are not implemented, they exit `2` | new, code from ADR-0024 |

Rule 17 does not concern the default path `~/.config/bombarda/config.toml`: a missing default file is not an error.

On the command line, `bombarda` followed by flags, or by nothing, is `bombarda run` (specification §3.C), except for `--help` and `-h`, which show the help of the program. The error of rule 12 ends by pointing to `bombarda --help`.

## Consequences
- **Narrows specification §3.B:** `--duration` has an upper bound, `--out` requires `--save`, and a random seed is shown at the start of a run as well as at its end.
- A script that passes `--blind` and keeps `--model` or `--api-base` has to drop them. An exported `BOMBARDA_MODEL` needs no change (rule 15).
- Until the configuration file is read (M2-12), the model comes from `--model` or `BOMBARDA_MODEL` only, so rule 12 does not mention the file yet. When it is read it becomes the last source, behind the flag and the variable (ADR-0006), and its model is ignored with `--blind` like the variable.
- Rules about devices, installed apps and the content of the files are not decided here: they belong to the tasks that read them.
