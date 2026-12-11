# ADR-0039 — Selecting the splits of an `.apks` archive from `toc.pb`

- **Status:** Accepted
- **Date:** 2026-12-11
- **Originating open decision:** D-37

## Context
Backlog task M2-6 installs bundletool `.apks` archives without bundletool ([ADR-0009](0009-package-formats.md)). [S-02](../05-spikes.md#s-02--split-apks) showed that this works if the selection reads `toc.pb`, the table of contents of the archive, and refuses what it does not know: its first throwaway selector had five defects that only the comparison with bundletool showed. `toc.pb` is a protocol buffers message (`BuildApksResult`).

## Options considered
**Reading `toc.pb`:**

1. **A decoder of the protobuf wire format in the standard library**, with the field numbers that are needed pinned in one module. No new dependency; the reader sees every field, so it can refuse the ones it does not know. The field numbers are kept by hand.
2. **The `protobuf` runtime and code generated from bundletool's `.proto` files** — the parsing is not ours to get right, at the price of a runtime dependency, generated code in the repository and its regeneration. Unknown fields are kept aside by the runtime and would have to be looked for to refuse them.

**What to do with an unknown targeting:** refuse the whole archive, or only an archive in which it would change what this device gets. The second needs the meaning of what is unknown.

## Decision
**Option 1**, and the whole archive is refused.

**Reading.** `wire.py` reads the wire format and `toc.py` the messages, with the field numbers of [bundletool 1.18.3](https://github.com/google/bundletool/tree/1.18.3/src/main/proto) (`commands.proto`, `targeting.proto`). A field that says nothing (an empty message) is as if absent. Outside the targeting messages, unknown fields are ignored. No runtime dependency is added.

**Refused**, with a message and before the device is touched, wherever it is in the archive, on-demand content included:

- a targeting other than SDK version, ABI, screen density and language: multiple ABIs, texture compression format, SDK runtime, sanitizer, device tier, country set, device group, or a field that is not known, down to the single values;
- a module with a condition of delivery;
- a targeted asset pack (any asset slice that is not the one every device takes);
- an APK for a system image, an APEX or an archived app, or of an unknown kind;
- a module that does not say how it is delivered, and an archive without `toc.pb`.

**Selecting**, as the device matchers of bundletool do, each APK on its own targeting:

- the variant whose SDK, ABI and density targeting match, no sibling named in `alternatives` fitting better; the one for the highest SDK if two match, instant variants apart;
- in a split variant: the base, the install-time modules and what they depend on, and the install-time asset packs. From each module every APK that matches: one ABI (the first the device prefers), one density (the one Android would take resources from), every language of the device;
- in a standalone variant: the one APK that matches;
- a module split by ABI or density with nothing for this device refuses the archive. On-demand and fast-follow content is not installed.

**The device** is read as `bundletool get-device-spec` reads it: the SDK from `ro.build.version.sdk` (one more on a preview), ABIs and locales from `am get-config`, the density from `ro.sf.lcd_density` or `qemu.sf.lcd_density` and otherwise from `wm density`. The other values bundletool reads (features, GL extensions, memory, model) only serve targetings that are refused.

**Installing.** An archive is recognised by its content, a zip with `toc.pb` and no manifest, and arrives as `AppArtifact(base=…)` with no splits: the port does not change. Only the selected members are written, under their file names, into a temporary folder that is removed afterwards, and then installed and checked as any split set ([ADR-0038](0038-apk-install-launch-rules.md)).

**The archive is not trusted.** A path in `toc.pb` must be relative, without `..`, `.`, empty parts or backslashes, and end with `.apk`; a symbolic link and two members of the same file name are refused. `toc.pb` may be 16 MiB, one APK 4 GiB and the selected APKs 8 GiB together, by the sizes the archive declares, which `zipfile` does not read beyond.

## Verification
`scripts/build_install_app.py` builds the test app into archives of several shapes and records what `bundletool extract-apks` 1.18.3 takes from five of them for 360 device specs (SDK 19 to 37, five ABI lists, four densities, three locale lists). The tests require the same files, or a refusal from both, for all 1800. Two more archives, with texture targeting and with a conditional module, are refused here while bundletool serves them.

**On devices** (2026-12-11, test app only), with an archive of the app and one with an install-time asset pack:

| | Android 17 (Pixel 10a, arm64, two locales) | Android 16 (x86_64 emulator) | Android 10 (x86_64 emulator) |
|---|---|---|---|
| Device spec equal to `bundletool get-device-spec` | yes | yes | yes |
| Install and launch through the driver | works | works | works |
| Same files installed as by `bundletool install-apks` | not compared | yes | yes |

## Consequences
- A new targeting dimension of bundletool is refused until it is added; a newer bundletool also means checking the pinned field numbers and recording the selections again.
- Archives with texture, device tier or country set targeting, common among games, and archives with a conditional module cannot be installed in v0.1, even if what they target would not be installed.
- The completeness check of ADR-0038 applies to what was selected: the selection itself is what makes the set whole, since `Success` says nothing of a missing language, feature or asset pack.
- Unpacking needs as much free space in the temporary folder as the selected APKs.
