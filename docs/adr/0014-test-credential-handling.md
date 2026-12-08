# ADR-0014 — Test credential handling

- **Status:** Accepted
- **Amended by:** ADR-0021
- **Date:** 2026-12-08
- **Originating open decision:** D-13

## Context
To get past login screens, the LLM-driven navigation must enter a test account's username and password. Credentials need a storage location and must never reach logs, reports or LLM requests.

## Options considered
1. **TOML configuration with environment variable override** — credentials in `~/.config/bombarda/config.toml`, a warning if the file is readable by others, `BOMBARDA_TEST_USERNAME` / `BOMBARDA_TEST_PASSWORD` taking precedence (CI secrets). Simple and works everywhere.
2. **System keyring** — safer on a desktop, but unavailable in CI and headless machines, and adds a dependency.
3. **Environment variables only** — inconvenient for daily terminal use.

## Decision
Credentials come from the TOML configuration, overridden by environment variables; the LLM only ever sees `{{username}}` / `{{password}}` placeholders, which the device adapter substitutes at input time.

## Consequences
- Real values never appear in logs, the command ring buffer or reports: those keep the placeholder, so replay (ADR-0011) remains shareable.
- The domain models credentials as a `Secret` value object whose string representation is `***`.
- Bombarda warns when the configuration file permissions are wider than `600`.
- A keyring source can be added later as a third provider without changing the rest.
