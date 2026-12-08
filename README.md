# Bombarda

> Hybrid adversarial engine (AI + deterministic chaos) that makes "vibe-coded" Android mobile apps crash and isolates every crash in a reproducible report.

**Project status:** 🧭 *Planning* — no code yet. Work is ongoing on Milestone 0 (decisions and technical spikes).

---

## ⚠️ Legal and ethical disclaimer

Bombarda is a *dual-use* tool intended for **authorized QA and security testing**.

- Use it **only** on apps you own or for which you hold **explicit written authorization** from the owner.
- Stress sessions can generate traffic toward the app's backends: do not use it against third-party services without permission, and enable `--polite` when the app talks to production servers.
- Tests on physical devices can change settings, delete app data and stress the hardware. The user is solely responsible for the use of the tool.

*(Provisional text — the final version is backlog task M0-6.)*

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
| [docs/adr/](docs/adr/) | Architecture Decision Records |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Branch, commit and PR conventions, architecture rules |

## License

Bombarda is licensed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) and [ADR-0002](docs/adr/0002-apache-2-0-license.md).
