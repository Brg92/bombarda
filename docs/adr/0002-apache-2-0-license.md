# ADR-0002 — Apache-2.0 as the project license

- **Status:** Accepted
- **Date:** 2026-12-07
- **Originating open decision:** D-03

## Context
The specification defines Bombarda as an open source tool (§1) and requires a dual-use disclaimer in the README (§8), but does not pick a license. The license must be in place before the repository is made public. Constraints:
- Main dependencies use permissive licenses: androguard (Apache-2.0), uiautomator2 (MIT), LiteLLM (MIT).
- The tool targets developers, QA engineers and reviewers, including inside companies and CI pipelines.
- The roadmap points toward a mobile security vulnerability scanner, an area where patent claims are more likely than in a plain test runner.

## Options considered
1. **MIT** — shortest and most widely understood; compatible with everything. No explicit patent grant and no patent retaliation clause.
2. **Apache-2.0** — permissive like MIT, compatible with all current dependencies; adds an explicit patent grant from contributors and terminates it for anyone who sues over patents (§3). Requires keeping the LICENSE and NOTICE files and marking modified files. Incompatible with GPL-2.0-only code.
3. **GPL-3.0 / AGPL-3.0** — keeps derivatives open, including SaaS use with AGPL. Discourages adoption in commercial tools and internal company pipelines, which are a primary audience.

## Decision
Bombarda is released under the **Apache License 2.0**.

## Consequences
- `LICENSE` contains the unmodified Apache-2.0 text; `NOTICE` holds the copyright line. The README links both.
- Contributions are accepted under the same license (Apache-2.0 §5, inbound = outbound); no CLA is required.
- Every source file starts with an SPDX header: `# SPDX-License-Identifier: Apache-2.0`. Enforcement (e.g. a pre-commit check) is part of M1-1.
- New dependencies must be license-compatible: permissive licenses (MIT, BSD, Apache-2.0, ISC, PSF) are fine; GPL-2.0-only code cannot be included; LGPL/GPL dependencies need a case-by-case review before adoption.
- `pyproject.toml` declares `license = "Apache-2.0"` (M1-1).
- The license does not replace the dual-use disclaimer: the README keeps it as a separate section (final text in M0-6).
