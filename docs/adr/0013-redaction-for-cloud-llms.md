# ADR-0013 — Redaction of data sent to cloud LLMs

- **Status:** Accepted
- **Date:** 2026-12-08
- **Originating open decision:** D-10

## Context
To navigate, the LLM receives UI tree text and possibly screenshots. In `-p` mode on an app with a real signed-in account, the screen can contain personal data (names, emails, phone numbers, IBANs, messages, tokens). With a cloud provider this data leaves the host; with a local model it does not.

## Options considered
1. **Redaction on by default for cloud providers** — recognizable patterns are replaced with placeholders before sending; disabled for local models; `--no-redact` to turn it off; a warning on first cloud use. Heuristic: it cannot catch everything.
2. **Warning only** — simpler, but easy to send real data without noticing.
3. **Forbid cloud providers in `-p` mode** — too restrictive for developers testing their own app with a test account.

## Decision
When the configured model is a cloud provider, the LLM adapter redacts emails, phone numbers, IBANs and card numbers, tokens and JWTs, and IP addresses before sending; redaction is off for local models and can be disabled with `--no-redact`; the first run with a cloud provider shows a warning explaining what is sent and the limits of redaction.

## Consequences
- Placeholders keep the UI navigable (`<EMAIL>`, `<PHONE>`…): the LLM does not need real values to choose an action.
- Redaction of screenshots (see ADR-0016) is harder and is stated as a limit in the warning.
- Test credentials are never sent at all (ADR-0014); redaction is a second line of defense.
- Redaction rules are pure functions with unit tests on representative samples.
