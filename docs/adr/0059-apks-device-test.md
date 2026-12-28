# ADR-0059 — Testing an `.apks` install on a device

- **Status:** Proposed
- **Date:** 2026-12-28
- **Originating open decision:** D-57

## Context
The `.apks` path of the Android driver ([ADR-0041](0041-apks-split-selection.md)) is tested offline against recorded `toc.pb` files, and was checked on devices once, by hand, as check 4b of the [M2 exit tests](../08-manual-tests.md#milestone-2--device-reconnaissance). Backlog task M3-14 turns that check into an opt-in device test. It has to say where the archive comes from, where the test lives, what it expects on a device it has never seen, and what "the app starts" means.

## Options considered
**The archive:**

1. **A committed fixture**, built by `scripts/build_install_app.py` and listed in `SHA256SUMS`. The bytes installed are the bytes reviewed and the host needs no bundletool or Java; one more binary, rebuilt by hand.
2. **Built by the test** with bundletool and a JDK. No binary, at the price of two more tools on the host and bytes nobody reviewed.

**The expected set of splits:**

1. **The adapter's own spec reader and selector**, plus invariants that do not use the selector. It asserts what the backlog asks, that the device holds what Bombarda chose; the selector itself is proven offline.
2. **Rules written again in the test** — a second selector to keep right.
3. **`bundletool extract-apks` at test time** — excluded with option 2 above.

**The start of the app:** a launch, a settle wait and the crash buffer; or the crash sentinel around the launch, which is stronger and makes an install test depend on the sentinel.

## Decision
The archive is a committed fixture, and the test compares the device with what the adapter selects.

- **Fixture.** `fixtures/install-app/dist/app.apks` is the archive of the test app with every split (51 APKs, 741,120 bytes). Two builds with the same tools give the same bytes. The two single APKs keep their limit of 200,000 bytes together; the archive has its own limit of 1,000,000 bytes.
- **Offline cases.** No new recorded selection: the `toc.pb` of the archive is byte for byte `default.toc.pb`, whose 360 device specs are already compared with bundletool, and a test keeps the two equal.
- **Location.** `tests/contracts/test_android_apks_install.py`, outside the `DeviceDriver` contract class, which also runs against the fake while `.apks` is Android only. It has the gate and the skip of the contract on a device (`BOMBARDA_TEST_DEVICE`). With the variable set and no `aapt2`, it fails instead of skipping.
- **Oracle.** The spec is read with `parse_device_spec`, the APKs are chosen with `select_apks`, and their names on the device come from their manifests, read with `ApkReader`. The set of `pm path` must equal it. Independently of the selector: one base; in each installed module exactly one ABI split, for the first ABI of the device that the archive has, and at most one density split; the install-time feature and its ABI split present; every installed file is an APK of the archive.
- **Start.** The driver launches the app, the test waits the settle window of a session (5 s), then requires a running process and no line naming the package in the crash buffer since the launch, by the clock of the device. The buffer is read with the logcat transport of the sentinel, for a bounded time.
- **Disagreement.** A device that holds another set, or on which the app does not start, fails the test. It is neither loosened nor marked as expected.
- **Existing install.** The test app is uninstalled before the test, which says so if it was there, and again when the test ends. Nothing else on the device is touched.

## Consequences
- A change to `fixtures/install-app/src` means rebuilding the archive with the other artifacts; the checksum test fails otherwise.
- The device test needs `adb` and `aapt2`; it needs neither bundletool nor Java.
- A crash later than the settle window is not seen.
- A wrong selection that keeps the invariants, such as a missing language split, is caught by the offline cases and not by this test.
- The nightly emulator job (M3-15) can run the module as it is, with `BOMBARDA_TEST_DEVICE` naming its emulator.
