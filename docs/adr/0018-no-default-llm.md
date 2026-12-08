# ADR-0018 — No implicit default LLM model

- **Status:** Accepted
- **Date:** 2026-12-08
- **Originating open decision:** D-17

## Context
The specification makes Bombarda LLM-agnostic: `--model` takes a LiteLLM model name, read from the configuration file or the environment, with no default value. Whether a model should be preselected was never decided.

## Options considered
1. **No implicit default** — an LLM session does not start without a configured model; `doctor` explains how to configure one; `--blind` always works without an LLM. No unexpected cost or data transfer; one setup step on first use.
2. **Local default (e.g. an Ollama model)** — free and private, but requires Ollama and a downloaded model, and small models may not navigate well (spike S-09).
3. **Cloud default (e.g. a cheap "flash" model)** — works well immediately, but still needs an API key and ties the default to one vendor, against the LLM-agnostic goal.

## Decision
Bombarda has no implicit default model: LLM navigation requires `--model`, the configuration file or `BOMBARDA_MODEL`; without one, LLM sessions fail with guidance and `--blind` remains available.

## Consequences
- `doctor` reports the configured model and endpoint; if none is set and a local Ollama server is detected, it suggests a local model.
- The documentation recommends a model (local and cloud) chosen from the outcome of spike S-09; the recommendation can change without changing behavior.
- No session ever sends data to a provider the user did not explicitly configure, which supports ADR-0013.
