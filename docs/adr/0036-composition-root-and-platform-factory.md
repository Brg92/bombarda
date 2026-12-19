# ADR-0036 — Composition root and platform factory

- **Status:** Accepted
- **Amended by:** ADR-0045
- **Date:** 2026-12-10
- **Originating open decision:** D-34

## Context
§4.B of the specification assembles all dependencies in a single place at CLI startup, based on the user's flags, and uses an Abstract Factory (`PlatformFactory`) that instantiates the family of adapters of the detected target. §7 puts that composition root in `cli.py`.

When the composition root is written (M2-8), only one adapter exists, the Android `DeviceDriver`, and the [domain model §5.2](../06-domain-model.md#52-arriving-later) designs a factory with four methods. Android is also the only platform ([ADR-0003](0003-no-ios-placeholders.md)). Nothing says when the device is first contacted or how the asynchronous ports ([ADR-0008](0008-async-core-thread-bridged-adapters.md)) meet a synchronous command line. The configuration loader, `config.py` ([ADR-0034](0034-configuration-file-loading.md)), sits at the top of the package as §7 draws it, and so in no layer of the import contract.

`adbutils` adds a constraint: it builds a client when it is imported, reading `ANDROID_ADB_SERVER_PORT`. A value that is not a number raises `ValueError` on import, so a module-level import of it anywhere below `cli.py` would end every command, `--help` included, in a traceback with exit code `1`, which [ADR-0024](0024-session-end-rules-and-exit-codes.md) reads as findings.

## Options considered
1. **Where to assemble:** (a) in `cli.py`, as §7 says; (b) in a module of its own under `cli.py`. (b) keeps `cli.py` shorter, but deviates from §7 with nothing yet to gain.
2. **Factory methods:** (a) only those whose adapter exists; (b) all four, the missing ones raising `NotImplementedError`; (c) all four ports and placeholder adapters. (a) changes the port again in M3 and M4; (b) and (c) add code that only fails.
3. **Platform:** (a) selected by `--platform`; (b) detected from the connected device. With one platform (b) detects nothing, and it would contact the device while assembling.
4. **Driver instances:** (a) one per factory, built on first use; (b) a new one at every call. (b) leaves the factory without state, but callers cannot count on getting the same adapter.
5. **Import of the Android adapter:** (a) inside the factory method that builds it; (b) at module level, with `cli.py` catching around its own imports. (b) spreads knowledge of an Android library into the command line.
6. **Where `config.py` sits in the `layers` contract:** (a) as an independent sibling of `infrastructure`; (b) as a layer of its own between `cli` and `infrastructure`; (c) in no layer. (b) lets the loader import adapters; (c) lets any layer import it.

## Decision
`cli.py` is the composition root: a synchronous function, `compose`, turns the validated options of a command into its dependencies through the `PlatformFactory` that `--platform` selects, and does no I/O (options 1a, 2a, 3a, 4a, 5a and 6a).

- **Top layer.** `bombarda.cli` is the highest layer of the `layers` contract: it may import every layer, and none of them may import it.
- **Configuration.** `bombarda.config` is the layer right below it, an independent sibling of `bombarda.infrastructure`: neither imports the other, no layer below imports it, and only `cli.py` reads the configuration file and passes its values on.
- **A growing port.** `PlatformFactory` exposes only the adapters that exist, today `device_driver()`. `static_analyzer()` and `crash_sentinel()` arrive with their adapters in M3 and `ui_adapter()` in M4, as `SessionContext` grows with the slices ([ADR-0029](0029-session-context-grows-with-the-slices.md)).
- **Selection.** An explicit mapping gives the factory constructor of each `--platform` value. The validation of the flag does not change ([ADR-0032](0032-cli-flag-validation.md)).
- **Lifetimes.** `compose` builds the factory; no module holds a factory or an adapter. A factory builds its driver on the first call and returns the same one afterwards.
- **No I/O.** Assembling connects to no server and starts no process. The device is first contacted when a use case calls the driver.
- **asyncio.** `compose` stays synchronous. Each command runs its use case with one `asyncio.run` in `cli.py`; no event loop is started while nothing awaits.
- **Late import.** `AndroidPlatformFactory` imports the driver and the transport when it builds the driver. A `ValueError` raised by that import becomes a `PortError`, which the command prints on one line before exiting `2`.

## Consequences
- **Clarifies specification §4.B:** the platform is not detected from the target: `--platform` names it, and only `android` is accepted ([ADR-0003](0003-no-ios-placeholders.md)).
- A new platform is a factory and one entry in the mapping. A new adapter changes the port and every factory, the fake one included.
- The `PlatformFactory` contract suite runs against the fake platform and the Android one. Building does no I/O, so the Android variant needs no device and runs in CI.
- Importing `adbutils` opens one local socket, an IPv6 support probe of `urllib3` (through `requests`) that binds to `::1` port 0 and connects to nothing. It happens when the first driver is built, and it is the only socket composition opens.
- `bombarda --help`, and any command that needs no device, no longer loads `adbutils`. An import inside a method is unusual; import-linter reads it like any other.
- Until M6-7, an unexpected exception raised while assembling still exits `1`.
