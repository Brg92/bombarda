# ADR-0006 — TOML as the only configuration format

- **Status:** Accepted
- **Amended by:** ADR-0034
- **Date:** 2026-12-08
- **Originating open decision:** D-01

## Context
The specification defaults `--config` to `~/.config/bombarda/config.toml`, but the repository structure (§7) lists `config.example.yaml` and the flag description accepts "YAML/TOML". The configuration holds the LLM provider and model, endpoints, test credentials and network limits; it is flat.

## Options considered
1. **TOML only** — parsed by `tomllib` (standard library since Python 3.11), same format as `pyproject.toml` and the Python tooling ecosystem, fewer parsing pitfalls than YAML.
2. **YAML only** — familiar, but adds a dependency and YAML's implicit typing pitfalls (`no` → `false`, indentation errors).
3. **Both** — doubles tests and documentation and needs a precedence rule when both files exist.

## Decision
User configuration is TOML only, read with `tomllib` and validated by `pydantic-settings` in the configuration adapter; the repository ships `config.example.toml`.

## Consequences
- **Deviation from the specification:** §7 (`config.example.yaml` becomes `config.example.toml`) and §3 (`--config` accepts TOML only).
- YAML is used only where it is the natural format, such as optional front-matter in Markdown skills; PyYAML is not needed for configuration.
- Environment variables override file values (see the credential handling decision).
- `.gitignore` already ignores `config.toml` and keeps `config.example.toml`.
