# Manual Tests

> What the automated suite cannot show: how Bombarda behaves on a real phone, a real emulator and a real terminal.

Each milestone ends with a manual run of its new commands on one physical device and one emulator. The run is recorded here at the milestone exit, one section per milestone, so that a later change can be compared with what was seen. A check lists the exact command, what the documents say should happen, what happened, the exit code and a verdict. A failure caused by a product bug is not fixed in the PR that records it: it is described, and a `fix/` PR follows.

**Personal data.** The physical device belongs to the maintainer. Nothing that identifies it or its owner is written here: serials are shortened to their last 4 characters, the list of its apps is never copied (only a count), and third-party apps appear only when they are `dev.bombarda.testapp` or on an emulator. Raw outputs are kept outside the repository.

## Milestone 2 — device reconnaissance

Run on 2026-12-12 against `main` at `816abc3`.

### Host

| | |
|---|---|
| OS | Pop!_OS 22.04 LTS, Linux 7.2.15 |
| Tools | uv 0.12.22, Python 3.13.16 |
| `adb` | 1.0.41 (37.0.3) |
| Java | OpenJDK 21.0.8 |
| SDK build-tools | 36.1.0 (34.0.0, 35.0.0 and 36.0.0 also installed); `aapt2` 2.20 |
| Emulator | 37.3.10.0, `/dev/kvm` usable |
| bundletool | 1.18.3 (to build the `.apks`) |

### Environments

| | Physical device | Emulator |
|---|---|---|
| Model | Pixel 10a | `sdk_gphone64_x86_64` (AVD `Medium_Phone_API_36.1`) |
| Android | 17, API 37 | 16, API 36 |
| ABI | arm64-v8a | x86_64 |
| Connection | USB, serial ending `…8490` | local, `emulator-5554`, started headless and read-only |

### Physical device (Pixel 10a, Android 17)

| # | Check | Command | Expected | Actual | Exit | Result |
|---|---|---|---|---|---|---|
| 1 | `doctor` | `uv run bombarda doctor` | Every check listed; the device line is `ok`; no error line | 11 lines, `…8490: device` is `ok`; warnings only for `retrace` (fallback `d8.jar`, no command-line tools on the host) and `model` (none configured): "0 errors, 2 warnings" | 0 | Pass |
| 2 | `list` | `uv run bombarda list` | The device with its model, API level, kind and link, then its third-party apps | `…8490: Pixel 10a, API 37, physical, usb` and 298 apps; `dev.bombarda.testapp` is not among them | 0 | Pass |
| 2b | `list` after check 4 | `uv run bombarda list` | The test app is listed | 299 apps; `dev.bombarda.testapp  1.0 (1)` listed | 0 | Pass |
| 2c | `list`, device not authorized | `uv run bombarda list` after revoking the USB debugging authorizations on the phone and re-plugging without accepting | The device is named with its state and what to do (M2-14, [ADR-0042](adr/0042-milestone-2-hardening.md)) | "No device is ready…", then `…8490: not ready (unauthorized): accept the USB debugging prompt on the device`, on standard output; nothing on standard error | 0 | Pass |
| 2d | `doctor`, device not authorized | `uv run bombarda doctor` | A warning for the device with the hint; no error | `warning  device  …8490: unauthorized`, hint "accept the USB debugging prompt on the device"; "0 errors, 3 warnings" | 0 | Pass |
| 3a | `DeviceDriver` contract | `BOMBARDA_TEST_DEVICE=…8490 uv run pytest tests/contracts/test_android_device_driver.py --no-cov -rxX` | Passes; each expected failure names a later task | 11 passed, 4 expected failures: `…[kill]` (M3), and the placeholder typing, literal placeholder and secret-in-detail tests (M4 each). Run time 36 s | 0 | Pass |
| 3b | `HostDiagnostics` contract | `BOMBARDA_TEST_DEVICE=…8490 uv run pytest tests/contracts/test_android_host_diagnostics.py --no-cov` | Passes | 16 passed, none skipped | 0 | Pass |
| 4a | Install, single APK | Contract `test_installs_an_app_and_lists_it` with `fixtures/install-app/dist/app.apk`, and `test_does_not_install_a_set_that_is_not_complete` with `base-master.apk` | The app is installed and listed; the incomplete set is refused and leaves nothing behind | Both passed as part of 3a. `run -a` does not install yet (see deviations) | 0 | Pass |
| 4b | Install, `.apks` | `AndroidDriver.install` on an `.apks` built from the test app (script outside the repository, 51 APKs in the archive) | Only the splits for this device: base, `arm64_v8a`, density 420 dpi (`xxhdpi`), locale `it`, and the install-time feature with its `arm64_v8a` | 6 files on the device: `base`, `config.arm64_v8a`, `config.it`, `config.xxhdpi`, `feature`, `feature.config.arm64_v8a`. The app started and was running 3 s later, with no crash line in the crash buffer | 0 | Pass |

The test app was uninstalled from the phone before its authorization was revoked; `pm list packages dev.bombarda.testapp` then found nothing. It is the only package that was installed, started, stopped or removed on the phone.

On Android 17 the S-02 rules ([ADR-0040](adr/0040-apk-install-launch-rules.md), [ADR-0041](adr/0041-apks-split-selection.md)) hold: the splits chosen for the device are the ones installed, and the density split is among them, since the app that needs it did not crash at launch.

**Result: 9 of 9 pass** (rows 1, 2, 2b, 2c, 2d, 3a, 3b, 4a, 4b).

Row 4b, on the phone and on the emulator, is now automated by `tests/contracts/test_android_apks_install.py` ([ADR-0059](adr/0059-apks-device-test.md)); the rows stay as the record of M2.

### Emulator (API 36, x86_64)

| # | Check | Command | Expected | Actual | Exit | Result |
|---|---|---|---|---|---|---|
| 1 | `doctor`, only the emulator | `uv run bombarda doctor` | Every check listed; no error | `emulator-5554: device` is `ok`; "0 errors, 2 warnings" (same two as on the phone); `emulators`: no orphan | 0 | Pass |
| 2 | `list` | `uv run bombarda list` | The emulator, virtual, with its apps | `emulator-5554: sdk_gphone64_x86_64, API 36, virtual, local` and 2 apps (`dev.bombarda.testapp` and one debug app of the maintainer) | 0 | Pass |
| 3a | `DeviceDriver` contract | `BOMBARDA_TEST_DEVICE=emulator-5554 uv run pytest tests/contracts/test_android_device_driver.py --no-cov -rxX` | As on the phone | 11 passed, 4 expected failures (M3, M4, M4, M4). Run time 21 s | 0 | Pass |
| 3b | `HostDiagnostics` contract | `BOMBARDA_TEST_DEVICE=emulator-5554 uv run pytest tests/contracts/test_android_host_diagnostics.py --no-cov` | Passes | 16 passed | 0 | Pass |
| 3c | `EmulatorLauncher` contract | `BOMBARDA_TEST_AVD=Medium_Phone_API_36.1 uv run pytest tests/contracts/test_android_emulator_launcher.py --no-cov` | Passes; boots the AVD four times and stops each instance | 4 passed in 58 s; no emulator left, with the phone connected and untouched | 0 | Pass |
| 4a | Install, single APK | Contract tests as in 3a | As on the phone | Passed as part of 3a | 0 | Pass |
| 4b | Install, `.apks` | As on the phone | Base, `x86_64`, `xxhdpi` and the feature with its `x86_64`; no `it` or `de` split, because the emulator is `en-US` | 5 files: `base`, `config.x86_64`, `config.xxhdpi`, `feature`, `feature.config.x86_64`. The app started with no crash line | 0 | Pass |
| 6a | Autostart, normal end | `BOMBARDA_AVD=Medium_Phone_API_36.1 uv run bombarda run -p dev.bombarda.testapp --blind`, nothing connected | A headless emulator is started, used, stopped; `run` ends as not implemented | "no device is ready: starting an emulator", then "Using: emulator-5554 (started by Bombarda, which stops it)", then "`bombarda run` is not implemented yet (backlog M3-8)"; afterwards no `qemu` process, no device, `doctor` reports no orphan | 2 | Pass |
| 6b | Autostart, Ctrl+C | The same, with Ctrl+C pressed by the maintainer once the line "starting the emulator" appeared | Exit 130, no traceback, the emulator stopped, no orphan | `Interrupted by SIGINT`; no `qemu` process, no device, `doctor`: "emulators: no orphan left by Bombarda" | 130 | Pass |
| 6c | Autostart, SIGTERM | The same in the background, `kill -TERM` of the Bombarda process after 6 s, from another shell | Exit 143, the emulator stopped, no orphan | `Interrupted by SIGTERM`; the emulator had been running during the wait, none after; `doctor` reports no orphan | 143 | Pass |

**Result: 10 of 10 pass.**

### Host and both devices connected

These checks do not depend on the environment. They ran with the phone and the emulator connected, unless a line says otherwise.

| # | Check | Command | Expected | Actual | Exit | Result |
|---|---|---|---|---|---|---|
| 0 | Nothing connected | `uv run bombarda doctor`, `uv run bombarda list` | A warning for the missing device; an empty answer is an answer | `warning  device  no device connected`, "0 errors, 3 warnings"; `list`: "No device is ready. Connect one, or start a session with `bombarda run`, which starts an emulator." | 0 and 0 | Pass |
| 5a | Interactive selection | In a terminal (`script` keeps the pseudo-terminal): `uv run bombarda run --blind`, answers `2` then `2` | Both ready devices offered; after the choice the apps of that device; the target and a command to repeat the run | Menu of 2 devices (phone and emulator) with the line that points to `list` and `doctor`; chose the emulator; 2 apps listed with their versions; `Target: installed app dev.bombarda.testapp`; `Repeat with: bombarda -d emulator-5554 -p dev.bombarda.testapp --seed <seed> --blind`; then "not implemented yet (backlog M3-8)" | 2 | Pass |
| 5b | Partial names, through a pseudo-terminal | Answers `2`, then `bombarda` / `a` and `2` / `zzz` | A unique part selects the app; an ambiguous one lists the matches with their original numbers and asks again; no match says so | `bombarda` selected `dev.bombarda.testapp`; `a` listed both, with numbers 1 and 2, then `2` selected; `zzz`: "No package name contains 'zzz'." and, with the input ended, "no choice made: the input ended" | 2 | Pass |
| 5c | Ctrl+C at a prompt | `uv run bombarda run --blind`, then Ctrl+C at `Device [1-2]:` | Stops at once, no traceback | `Interrupted by SIGINT`, no traceback | not read | Pass |
| 5d | `--ci`, no target | `uv run bombarda run --ci --blind` | One-line usage error, no prompt ([ADR-0032](adr/0032-cli-flag-validation.md), [ADR-0043](adr/0043-interactive-target-selection.md)) | `Error: --ci needs --apk or --package: the app cannot be chosen interactively` | 2 | Pass |
| 5e | Standard input not a terminal, no target | `uv run bombarda run --blind < /dev/null` | One-line usage error, no prompt, before any device is contacted | `Error: no app given and this is not an interactive terminal: pass --package or --apk (see `bombarda list`)` | 2 | Pass |
| 5f | Several devices, `--ci`, no `--device` | `uv run bombarda run --ci --blind -p dev.bombarda.testapp` | One line that lists the serials and asks for `--device` ([ADR-0038](adr/0038-list-emulator-start-and-signals.md)) | `Error: several devices are ready (…8490, emulator-5554): pass --device with one of them` | 2 | Pass |
| 7a | Port out of range | `ANDROID_ADB_SERVER_PORT=99999 uv run bombarda list` | One line, no traceback, exit 2 | `Error: ANDROID_ADB_SERVER_PORT is not a port number: '99999'; set it to a port from 1 to 65535, or unset it` | 2 | Pass |
| 7b | Port not a number | `ANDROID_ADB_SERVER_PORT=abc uv run bombarda list` | The same | The same message with `'abc'` | 2 | Pass |
| 7c | `doctor` with a bad port | `ANDROID_ADB_SERVER_PORT=99999 uv run bombarda doctor` | An `error` line for the adb server, the other checks still reported ([ADR-0039](adr/0039-doctor-checks-and-exit-code.md)) | `error  adb server  ANDROID_ADB_SERVER_PORT is not a port number: '99999'`, other lines present | 2 | Pass |

**Result: 10 of 10 pass.**

### Totals

29 checks (9 on the phone, 10 on the emulator, 10 on the host), 29 pass, 0 fail. No traceback appeared in any run.

### Deviations from the plan

- **`run` needs `--blind`.** No model is configured on the host, and an LLM session is the default, so `bombarda run` without a target stops at "LLM navigation needs a model" before any menu ([ADR-0032](adr/0032-cli-flag-validation.md): flags are checked first). Checks 5 and 6 use `--blind`. This is the documented behaviour, not a defect.
- **`run -a` does not install yet.** For now `run` checks the flags, prints the session, takes its device and ends with "not implemented yet (backlog M3-8)". The install is therefore checked through the driver: the contract tests for the single APK, and a throwaway script outside the repository that calls `AndroidDriver.install` for the `.apks`. The `.apks` was built by `scripts/build_install_app.py` in a copy of the tree, so that no tracked file was rewritten; `dist/app.apk` came out byte for byte the same as the committed one.
- **Interactive choice of the app on the emulator.** In check 5a the emulator was chosen, so that the app menu was the short list of the emulator and the phone's apps were never printed. The phone was offered in the device menu and its selection path is the same code.
- **Checks 5b and 5c were also run through a pseudo-terminal**, in addition to the maintainer's own terminal, to reach the partial-name cases without typing them by hand.
- **Exit code of 5c not read.** That run was stopped from the Terminal panel after the message appeared, so only the message was seen; the exit code 130 of the same signal is shown by 6b.
- **Check 6** needs the phone unplugged and the emulator stopped. A first Ctrl+C attempt came after the boot, so the run ended normally (6a); the second one, pressed as soon as the start line appeared, is 6b.
- **Not exercised: `no USB access`** ([ADR-0044](adr/0044-devices-without-usb-access.md)). Showing it needs a phone whose device node the user may not open, which means changing the udev rules or the permissions of the host. Only its unit tests cover it for now.
- **Heading and link.** The heading of the M2 section carries no date, so that the link from the work plan keeps its fixed anchor; the date is on the line below it.

### Open findings

| # | Finding | Proposal |
|---|---|---|
| 1 | The description of `uv run bombarda run --help` is wrapped by hand at odd places ("For now the" / "flags are checked…" on separate short lines). Cosmetic, but the first thing a user reads. It changes source code, so it is not fixed here | Backlog item **[M3-13](02-backlog.md)** (0.5): write the description of `run` as a single paragraph that Typer wraps, review the other commands for the same fault, and test that no help holds a line break inside a sentence |
| 2 | No test installs an `.apks` on a device: the contract tests use `app.apk` and `base-master.apk`, and the archives of the `.apks` tests are only read. Check 4b was a one-off script | Backlog item **[M3-14](02-backlog.md)** (1): add an `.apks` of the test app to the `DeviceDriver` contract, opt-in like the rest of it (install, check the installed splits, start), so that it runs on the next real device; the archive needs a committed fixture or a build step. It turns check 4b into a test |

Both are in the [backlog](02-backlog.md) under M3.
