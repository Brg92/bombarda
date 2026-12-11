# ADR-0037 — Third-party app listing and its basic metadata

- **Status:** Accepted
- **Date:** 2026-12-10
- **Originating open decision:** D-35

## Context
Backlog task M2-2 asks for the "third-party app list and basic metadata". The port of [domain model §5.1](../06-domain-model.md#51-needed-in-m1), `DeviceDriver.list_apps`, returns `Sequence[PackageName]` and so has no place for any metadata. The [specification](../00-specification.md) only asks for the filtered list of installed third-party apps with their package name ready to copy (§3, `bombarda list`) and a list to pick from when no target is given (§2.A). The backlog and the port disagree, and what "third-party" and "basic metadata" mean is not defined.

`adbutils` returns the output of a shell command without its exit status ([ADR-0033](0033-android-device-detection.md) keeps Bombarda on that socket protocol), so a command that fails can only be recognized by what it prints.

## Options considered
For the metadata:

1. **A domain value `InstalledApp`, returned by `list_apps`** — one call gives every consumer (`bombarda list`, interactive selection, the existence check of `run -p`) what it needs. The port signature changes.
2. **Keep `list_apps` and add a second port method for the metadata** — no signature change, but a wider port, two calls per consumer and a list that can change between them.
3. **Package names only, and amend the backlog** — cheapest, but `list` and the pick list show bare names, and a version helps to tell a debug build from a store build.

For reading the versions on Android:

1. **One filtered `dumpsys package packages` for all packages** — one round trip, version code and name.
2. **`pm list packages --show-versioncode`** — needs API 28 and gives no version name.
3. **`dumpsys package <name>` per app** — one round trip per app.

## Decision
`DeviceDriver.list_apps` returns `Sequence[InstalledApp]` (option 1), sorted by package name with one entry per package, and the Android adapter reads the versions with one filtered `dumpsys` for all packages (option 1).

**`InstalledApp`** is a frozen value with `package: PackageName`, `version_name: str | None` and `version_code: int | None`; a known version code is not negative. It holds what the device reports. It is not `AppMetadata`, which stays the output of the static analysis of the package files.

**Third-party** means what `pm list packages -3` returns: packages without the system flag. A system app is not listed, even after an update from a store. The test target app ([ADR-0007](0007-test-target-app-in-repository.md)) is listed. Only the packages installed for the current user are listed: work profiles and other users are out of scope.

**Not part of the basic metadata:** the app label (it needs `aapt2` or the APK of every app), the installer, the install time, the debuggable flag and the target SDK.

**Commands.**

```text
pm list packages -3 --user current
dumpsys package packages | grep -E '^  Package \[|^    versionCode=|^    versionName=|^Hidden system packages:'
```

**Reading them.**
- Every non-blank line of the first output is `package:<name>`. Any other line is an error of the device and fails the call with a `PortError` that carries it. No line at all is a valid empty list.
- Of the second output only the entries before `Hidden system packages:` are read, and the first entry of a package: that section repeats updated system apps with their factory versions.
- A listed package without an entry has no version name and no version code, and is not an error. A version name that is empty or `null` is unknown. A version code that is not a number is unknown and logged.

**Amended on 2026-12-11.** The first command is `pm list packages -3 --user "$(am get-current-user)"`. On Android 10 (API 29) `--user current` lists no package and prints no error, so the list was silently empty; the number of the current user works on Android 10 and later. The measurements below were taken with `--user current`.

## Measurements
Taken on 2026-12-10 over the adb server socket, five runs of each command, on a physical phone (Android 17, API 37) and an emulator (Android 16, API 36). The raw outputs are not committed: the app list of a phone is personal data.

| | Phone | Emulator |
|---|---|---|
| Third-party apps | 298 | 0 |
| Package list, wall time | 0.15–0.18 s | 0.03–0.05 s |
| Filtered dump, wall time | 1.05–1.18 s | 0.28–0.31 s |
| Filtered dump, size (unfiltered) | 92 KB (4.3 MB) | 33 KB (1.1 MB) |
| Entries read from the dump | 661 | 259 |
| Entries after `Hidden system packages:`, all repeating an earlier one | 76 | 5 |

- `--user current` is accepted on both. A rejected argument is answered with an `Error: …` line in the output.
- The filtered dump has the same layout on both: no line is left unexplained, and every entry has one `versionCode=<n> minSdk=<n> targetSdk=<n>` line and one `versionName=` line, none of them empty or `null`.
- Every app listed on the phone has an entry in the dump, and the 298 version codes equal those of `pm list packages --show-versioncode`.
- Listing takes about 1.3 s on the phone, most of it spent by `dumpsys` itself.

The emulator had no third-party app when these were taken. With one installed afterwards, the adapter listed it with its version name and code in 0.3 s. API levels below 36 were not measured then (see the amendment above).

## Consequences
- The signature of a port changes before it has a consumer outside the tests; the fake driver and the contract change with it.
- An app that is listed can lack its versions, so every consumer handles `None`.
- The version name is text chosen by the app: whoever prints it must treat it as untrusted. A version name with line breaks can spoil the version shown for another app, never the list of packages, which comes from `pm` alone.
- The reading of the dump depends on the layout of `dumpsys`, which is not a stable interface. A changed layout or a failed dump shows as unknown versions, not as an error. A dump with no entry for any listed app is logged as a warning; a layout that keeps the entry headers and changes only the version lines stays silent.
- API levels below 36 are not verified.
- Labels, installer, install time, debuggable flag, target SDK and other users are left to later tasks.
