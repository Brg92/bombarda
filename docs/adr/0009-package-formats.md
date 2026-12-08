# ADR-0009 — Supported package formats in v0.1

- **Status:** Accepted
- **Date:** 2026-12-08
- **Originating open decision:** D-04

## Context
Bombarda installs the target from `-a` and, in `-p` mode, pulls it from the device for static analysis. Apps installed from the Play Store are split APKs (`pm path` returns several files); `.apks` is the archive produced by `bundletool`; `.xapk` and `.apkm` are formats from third-party sites.

## Options considered
1. **Minimal support without Java** — single `.apk`; splits pulled from the device and reinstalled with `adb install-multiple`; `.apks` opened as a zip, selecting only the splits compatible with the device. Covers the real cases; our split selection must be validated.
2. **Require `bundletool` for `.apks`** — official split selection, but Java becomes a dependency checked by `doctor`.
3. **Single `.apk` only** — simplest, but `-p` mode on Play Store apps does not work.

## Decision
v0.1 supports single `.apk` files, device-pulled split APKs (reinstalled with `adb install-multiple`) and `.apks` archives unpacked without `bundletool`; `.xapk` and `.apkm` are not supported.

## Consequences
- **Condition:** confirmed by spike S-02. If our `.apks` split selection proves fragile, `bundletool` is added as an optional fallback detected by `doctor`, through a new ADR.
- The static mapper analyzes the base APK and merges manifests from splits where relevant.
- Unsupported formats fail early with a clear message.
