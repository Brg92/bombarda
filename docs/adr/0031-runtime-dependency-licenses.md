# ADR-0031 — Licenses of runtime dependencies: MIT-CMU and reviewed MPL-2.0 packages

- **Status:** Accepted
- **Date:** 2026-12-10
- **Originating open decision:** D-29

## Context
The first runtime dependencies arrive with Milestone 2. `adbutils`, named by the specification (§4 and §6) for the Android platform layer, is under the MIT license and requires `requests`, `deprecation`, `retry2` and `Pillow`. In its runtime tree (read from `adbutils` 2.12.0 on PyPI) the license check rejects two packages:

- **`certifi`** (MPL-2.0), required unconditionally by `requests`. [ADR-0027](0027-development-only-dependency-licenses.md) accepts MPL-2.0 for development-only dependencies alone, and the check fails on a reviewed package in the runtime dependency tree.
- **`pillow`** (MIT-CMU): a permissive license of the HPND family that is not among the ones [ADR-0002](0002-apache-2-0-license.md) lists.

Every other package of that tree is already accepted.

The Linux wheel of `adbutils` also embeds an `adb` binary (Android platform-tools), which a check of package metadata cannot see. `adbutils` falls back to it for the `adb` commands it runs, `adb start-server` among them, when `$ADBUTILS_ADB_PATH` is unset and there is no `adb` on `PATH` that answers `adb version`.

## Options considered
1. **Allow MIT-CMU, and accept MPL-2.0 for reviewed runtime packages, one entry per package and license** — keeps the library the specification names; every runtime exception is explicit and visible in review. The check has a second list to maintain.
2. **Drop `adbutils` and call the system `adb` through `subprocess` in the transport** — no runtime dependency, but a deviation from the specification, and the question returns with `uiautomator2` (M4) and LiteLLM, which also bring `requests` or `httpx` and therefore `certifi`.
3. **Allow MPL-2.0 for every runtime dependency without review** — rejected for the same reason as in ADR-0027: runtime dependencies would carry file-level obligations into redistributed builds without anyone deciding it.

## Decision
MIT-CMU joins the allowed licenses, MPL-2.0 is accepted for runtime dependencies reviewed one by one, and Bombarda never runs the `adb` binary embedded in `adbutils`.

1. **MIT-CMU** is added to the licenses ADR-0002 allows: permissive, no copyleft, notice-preserving like MIT and BSD.
2. **`certifi`** under **MPL-2.0** is accepted as a **reviewed runtime dependency**. The conditions of the acceptance, which also define the review of any future case, are:
   - the package is used unmodified;
   - it is installed from PyPI as its own distribution;
   - it is never vendored, copied or bundled into the sdist or the wheel of Bombarda.

   Under them, the file-level obligations of MPL-2.0 stay with the files of `certifi` and never reach the code or the license of Bombarda. Each accepted package has one entry in `RUNTIME_REVIEWED` in `scripts/check_licenses.py`, keyed to its normalized name and to the one license accepted for it, and a pull request that adds one is merged only with the maintainer's approval. The scope is weak (file-level) copyleft, as in ADR-0027.
3. **Bombarda never executes the `adb` binary embedded in the `adbutils` wheel and does not redistribute it.** Bombarda uses the system `adb` from platform-tools, the one `doctor` (M2-4) checks. How the driver enforces this is decided with the driver (M2-1), in its own ADR.

## Consequences
- Amends ADR-0027: its development-only rule still holds for the entries of `REVIEWED`; a runtime package is accepted only through `RUNTIME_REVIEWED`. A package is never in both.
- The check accepts a runtime-reviewed license for its package, in the runtime dependency tree too, and rejects every other license that is not on its allowlist. If `certifi` or `pillow` moves to such a license, the check fails and the package is reviewed again.
- `NOTICE` and the README do not change: Bombarda redistributes none of these packages.
- The check reads package metadata only. It sees neither the `adb` binary of `adbutils` nor the native libraries that the Pillow wheel bundles under their own licenses. Revisit this before Bombarda ships any package format that carries its dependencies.
- M2-1 has to keep `adbutils` away from its embedded binary, including when the `adb` on `PATH` is broken.
