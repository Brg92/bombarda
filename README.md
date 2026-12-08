# Bombarda

> Hybrid adversarial engine (AI + deterministic chaos) that makes "vibe-coded" Android mobile apps crash and isolates every crash in a reproducible report.

**Project status:** 🧭 *Planning* — no code yet. Work is ongoing on Milestone 0 (decisions and technical spikes).

---

## ⚠️ Legal and ethical disclaimer

Bombarda is a *dual-use* tool intended for **authorized QA and security testing**. You are solely responsible for how you use it.

- **Authorization:** use it **only** on apps you own or for which you hold **explicit written authorization** from the owner. Complying with applicable laws is your responsibility.
- **Backends:** stress sessions can generate traffic toward the app's servers. Do not use Bombarda against third-party services without permission. Use `--polite` (rate limiting, off by default) against production servers; its exact behavior depends on [spike S-06](docs/05-spikes.md).
- **Devices:** sessions can change device settings, lose app data (`--wipe` deliberately clears it) and stress the hardware of physical devices. Prefer emulators or dedicated test devices.
- **Real accounts:** automated actions are real. On a signed-in account Bombarda may send messages, make purchases or delete data. Use test accounts and test or sandbox backends.
- **Cloud LLMs:** with a cloud provider, on-screen text and sometimes screenshots leave your machine. By default, recognized emails, phone numbers, IBANs, card numbers, tokens and IP addresses are replaced with placeholders (`--no-redact` turns this off). Redaction cannot catch everything: names and messages can get through, and screenshots are harder to redact ([ADR-0013](docs/adr/0013-redaction-for-cloud-llms.md)). Your configured test credentials are never put into model requests: the model sees only placeholders ([ADR-0014](docs/adr/0014-test-credential-handling.md)). Anything the app itself shows on screen, such as a username, is treated like any other screen text and is subject to redaction.
- **No warranty, no liability:** Bombarda is provided "as is". See sections 7 (Disclaimer of Warranty) and 8 (Limitation of Liability) of the [Apache License 2.0](LICENSE).

To report a security issue in Bombarda itself, see [SECURITY.md](SECURITY.md).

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
