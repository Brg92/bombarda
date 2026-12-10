# ADR-0034 — Configuration file loading

- **Status:** Accepted
- **Date:** 2026-12-10
- **Originating open decision:** D-32

## Context
`run`, and `doctor` after it (M2-4), read a configuration file. The format is TOML ([ADR-0006](0006-toml-configuration.md)), it is one of the three sources of the LLM model ([ADR-0018](0018-no-default-llm.md)), behind `--model` and `BOMBARDA_MODEL` ([ADR-0032](0032-cli-flag-validation.md)), and a missing default file is not an error. Several points are open:
- ADR-0006 names `pydantic-settings`, which also reads environment variables, while the precedence of the sources and its special cases (an empty variable, `--blind`) are already code in the CLI;
- the specification gives `~/.config/bombarda/config.toml` as the default path, without saying how it reads with `XDG_CONFIG_HOME`;
- nothing says what happens with unknown keys, wrong types, blank values or a path that cannot be read;
- LiteLLM sends the key of the provider of a model, such as `OPENAI_API_KEY`, to whatever endpoint it is given, so an endpoint written for one model must not serve another one by accident.

## Options considered
For the validation library:

1. **`tomllib` and `pydantic`** — the precedence stays in one place, as explicit and tested code; no new distribution enters the runtime tree, since Typer already requires `pydantic`.
2. **`pydantic-settings`**, as ADR-0006 says — it maps every field to an environment variable implicitly, which would create undocumented `BOMBARDA_*` variables (credential fields included, where [ADR-0014](0014-test-credential-handling.md) wants named, deliberate overrides); it either splits the precedence across two places or needs custom settings sources; it adds `pydantic-settings` and `python-dotenv` for two fields.

For the endpoint of the file:

1. **A source of its own for each setting** — `api_base` of the file applies to any model unless `--api-base` is given; switching local models from the command line is shorter, but `--model openai/…` with an endpoint on a LAN host would send the key of a cloud provider there, over plain `http` if the endpoint says so.
2. **The endpoint belongs to the model of the file** — it is used only when the model comes from the file; no key reaches a host the user never paired with its provider.

## Decision
The configuration is read with `tomllib` and validated with `pydantic` in `src/bombarda/config.py`, strictly, and the file is the last source of the model, with the endpoint tied to it.

**Module.** `config.py` (specification §7) is an adapter of the outer ring, like the CLI that composes the application: only the CLI imports it, its Pydantic models never leave it, and it returns a frozen dataclass of the standard library ([ADR-0005](0005-pure-domain-pydantic-in-adapters.md)).

**Schema.** Both keys are optional:

```toml
[llm]
model = "ollama/qwen2.5"
api_base = "http://localhost:11434"
```

There is no key for API keys: those stay in the environment variables of each provider.

**Validation.**
- An unknown table or key is an error that names its path and says that it is not supported.
- Types are strict, with no conversion, and a blank `model` is an error: a blank value written in a file is a mistake, unlike an empty environment variable.
- `api_base` passes the same check as `--api-base` (ADR-0032, rule 16).
- A file that exists is read and validated whatever the mode, `--blind` included.

**Default path.** `$XDG_CONFIG_HOME/bombarda/config.toml` when `XDG_CONFIG_HOME` is an absolute path, otherwise `~/.config/bombarda/config.toml`. No file at that path, a parent that is a file included, means no values. Anything there that cannot be used is an error, as for a file given with `--config`: a directory or another file that is not regular, a dangling link, an unreadable file, text that is not UTF-8 or not valid TOML.

**Precedence.**
- Model: `--model`, then `BOMBARDA_MODEL`, then `llm.model`. A `BOMBARDA_MODEL` that is empty or holds only whitespace counts as unset. A blank `--model` is an error.
- Endpoint: `--api-base`, then `llm.api_base`, **only when the model comes from the file**. With a model from `--model` or `BOMBARDA_MODEL`, `llm.api_base` is ignored without a message. There is no `BOMBARDA_API_BASE`.
- `--blind` ignores both values of the file without a message.

**Order.** `--config` is checked first (ADR-0032, rule 17), then the file is loaded, then the other flags are validated. An error in the file is therefore reported before an error in another flag.

**Errors.** One line that starts with the path of the file, with the line and column of a syntax error or the path of the refused key. No message repeats a value. The exit code is `2` ([ADR-0024](0024-session-end-rules-and-exit-codes.md)).

## Consequences
- Amends ADR-0006: the file is validated by `pydantic`, a direct runtime dependency, not by `pydantic-settings`, which is reconsidered with the credentials and their environment overrides (M5-6). This is a deviation from specification §6; the rest of ADR-0006 stands.
- Amends ADR-0032: the default path honors `XDG_CONFIG_HOME` (rule 17), a variable that holds only whitespace counts as unset (rule 13), and the message of rule 12 also names the configuration file.
- A user who switches model from the command line passes `--api-base` again. With Ollama this is usually unnecessary, since LiteLLM defaults to the local server.
- `llm.api_base` has no effect in a file without `llm.model`.
- A `[credentials]` table is refused until M5-6 adds it.
- With `XDG_CONFIG_HOME` set elsewhere, a file in `~/.config/bombarda` is not read.
- A broken file stops a `--blind` run that would not have used its values.
- The file permission warning of ADR-0014 arrives with the credentials (M5-6).
