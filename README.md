# Bombarda

> Hybrid adversarial engine (AI + deterministic chaos) that makes "vibe-coded" Android mobile apps crash and isolates every crash in a reproducible report.

**Project status:** 🏗️ *Building* — Milestone 0 closed on 2026-12-09, Milestone 1 (skeleton and minimal domain) on 2026-12-10 and Milestone 2 (device reconnaissance) on 2026-12-12; Milestone 3 (blind end-to-end) is next. The plan is in [docs/01-work-plan.md](docs/01-work-plan.md).

---

## ⚠️ Legal and ethical disclaimer

Bombarda is a *dual-use* tool intended for **authorized QA and security testing**. You are solely responsible for how you use it.

- **Authorization:** use it **only** on apps you own or for which you hold **explicit written authorization** from the owner. Complying with applicable laws is your responsibility.
- **Backends:** stress sessions can generate traffic toward the app's servers. Do not use Bombarda against third-party services without permission. Use `--polite` (off by default) against production servers: it is **best-effort** pacing, not a guarantee. It delays new connections per host and cannot limit the rate of requests, and clients that ignore the system proxy bypass it ([ADR-0023](docs/adr/0023-polite-best-effort.md)).
- **Devices:** sessions can change device settings, lose app data (`--wipe` deliberately clears it) and stress the hardware of physical devices. Prefer emulators or dedicated test devices.
- **Real accounts:** automated actions are real. On a signed-in account Bombarda may send messages, make purchases or delete data. Use test accounts and test or sandbox backends.
- **Cloud LLMs:** with a cloud provider, on-screen text and sometimes screenshots leave your machine. By default, recognized emails, phone numbers, IBANs, card numbers, tokens and IP addresses are replaced with placeholders (`--no-redact` turns this off). Redaction cannot catch everything: names and messages can get through, and screenshots are harder to redact ([ADR-0013](docs/adr/0013-redaction-for-cloud-llms.md)). Your configured test credentials are never put into model requests: the model sees only placeholders ([ADR-0014](docs/adr/0014-test-credential-handling.md)). Anything the app itself shows on screen, such as a username, is treated like any other screen text and is subject to redaction.
- **No warranty, no liability:** Bombarda is provided "as is". See sections 7 (Disclaimer of Warranty) and 8 (Limitation of Liability) of the [Apache License 2.0](LICENSE).

To report a security issue in Bombarda itself, see [SECURITY.md](SECURITY.md).

---

## Choosing a model

Bombarda has no default model ([ADR-0018](docs/adr/0018-no-default-llm.md)): LLM navigation needs `--model`, the configuration file or `BOMBARDA_MODEL`, and `--blind` works without any model. The configuration file is `~/.config/bombarda/config.toml`, described in [config.example.toml](config.example.toml). The recommendation below comes from [spike S-09](docs/05-spikes.md#s-09--local-llm), run on one simple login screen, and is **provisional** until it is tried on the test app.

- **Local, recommended: `qwen2.5:7b`** with [Ollama](https://ollama.com) (about 4.7 GB). It got past the login in every run, at about 2 s per step. It has no vision, so screens with no readable UI tree get deterministic chaos only.
- **Local, for screens that need a screenshot: `qwen3-vl:4b`.** It also got past the login but is about 5 times slower, and finding controls on a canvas screen was usable but unreliable.
- **Integrated AMD GPU:** Ollama drops integrated GPUs by default. Start the server with `OLLAMA_IGPU_ENABLE=1` to use one.
- No cloud model has been tried yet.

---

## Project documentation

| Document | Content |
|---|---|
| [docs/00-specification.md](docs/00-specification.md) | Master blueprint: vision, CLI, architecture, stack |
| [docs/01-work-plan.md](docs/01-work-plan.md) | Milestones, sequencing, Definition of Done, test app |
| [docs/02-backlog.md](docs/02-backlog.md) | Tasks per milestone with estimates |
| [docs/03-open-decisions.md](docs/03-open-decisions.md) | Inconsistencies and choices to close before coding |
| [docs/04-risks.md](docs/04-risks.md) | Risk register |
| [docs/05-spikes.md](docs/05-spikes.md) | Technical spikes and the milestone each one belongs to |
| [docs/06-domain-model.md](docs/06-domain-model.md) | Domain model: value objects, entities, events, ports |
| [docs/07-state-machine.md](docs/07-state-machine.md) | Session state machine: states, transitions, error behavior, exit codes |
| [docs/adr/](docs/adr/) | Architecture Decision Records |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Branch, commit and PR conventions, architecture rules |

## License

Bombarda is licensed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) and [ADR-0002](docs/adr/0002-apache-2-0-license.md).
