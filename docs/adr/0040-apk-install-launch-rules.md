# ADR-0040 — Installing APKs and split sets, launching and stopping the app

- **Status:** Accepted
- **Date:** 2026-12-11
- **Originating open decision:** D-38

## Context
Backlog task M2-6 installs a single `.apk` and split sets, starts and stops the app. `.apks` archives follow in the same task and get their own decision. [S-02](../05-spikes.md#s-02--split-apks) sets the constraints: `Success` does not prove that a set is complete (Android 10 installs a base without its splits, and the app crashes at launch, which would be reported as a crash of the app), and a set must hold every file `pm path` returned, under its own name.

## Options considered
**Reading an APK on the host** (`install` returns the package name, and the checks need `package`, `versionCode`, `split`, `splitTypes` and `requiredSplitTypes`):

1. **`aapt2 dump xmltree --file AndroidManifest.xml`** — the specification already lists `aapt2` and `doctor` checks it. No Python dependency; installing needs the SDK build-tools.
2. **A reader of the binary XML format** (`zipfile` and chunk parsing) — no external binary, more code to keep right against files built by others.
3. **`androguard`** — named by the specification for the static mapper, at the price of a large dependency tree a milestone before it is needed.

`aapt2` of build-tools 34.0.0, 35.0.0, 36.0.0 and 36.1.0 printed the manifest of the same APK byte for byte alike, so the text is stable enough for option 1.

**Starting the app:**

1. **`cmd package resolve-activity`, then `cmd activity start -W -S`** — says whether the start was accepted and waits for the activity.
2. **`monkey -p <pkg> -c android.intent.category.LAUNCHER 1`** — one command. It injects an input event, prints its arguments and statistics, neither waits for the activity nor stops the app first, and does not say which activity it started. Its exit status did tell a missing app (252) from a started one (0).
3. **`start -S` without `-W`** — never blocks, but the process often does not exist yet when it returns (4 of 5 starts on Android 10), so "launched" could not be told from "not running".

## Decision

**Reading (option 1).** `aapt2` is the one of the newest build-tools under `$ANDROID_HOME`, then under `$ANDROID_SDK_ROOT`, then on `PATH`. Only the attributes of the `manifest` element are read; the version code is the long one, `versionCodeMajor` included. Without `aapt2` the install fails and names the build-tools and `bombarda doctor`. A file that is not a zip with an `AndroidManifest.xml` and the suffix `.apk` is refused before the device is contacted. `--apk` already checks the suffix in the CLI ([ADR-0032](0032-cli-flag-validation.md)); the adapter checks the content, and the suffix again because it is also reached with files that did not come from that flag and `adb install-multiple` silently leaves out other names.

**Pulling.** `fetch_artifact` copies every file of `pm path` with the sync service, each under its name on the device. Two files of the same name are an error. Each copy is compared with the size `stat` reports; a copy that fails or is short leaves no file behind. No hash is computed: no check needs one.

**Installing.** `adb -H <host> -P <port> -s <serial> install-multiple -r <files>`, with the `adb` on `PATH` ([ADR-0033](0033-android-device-detection.md)). The same command installs a single APK, so there is one output to read. No `-d`, `-t` or `-i`. It may take 120 s plus one second for every 4 MiB.

**Complete before installing.** All files have the same package and version code; exactly one has no `split`; split names and file names are unique; every name in a `requiredSplitTypes` is in the `splitTypes` of some file. A set that fails is refused before `adb` runs, naming what is wrong.

**Never `Success` alone.** Afterwards `pm path` must hold `base.apk` and `split_<name>.apk` for every split of the set, and the package dump the expected version code. Anything else is a failed install.

**Errors.** The port gains `InstallFailed`, a `PortError`. Each `INSTALL_FAILED_*` or `INSTALL_PARSE_FAILED_*` code becomes one line for the user, with the code; the output of `adb` is logged. A device that stopped answering is `DeviceUnavailable` instead.

**Port and artifact.** Neither changes: a single APK is `AppArtifact(base)`, a pulled set `AppArtifact(base, splits)`.

**Launch.** The first activity of the app that `cmd package resolve-activity` names for `MAIN`/`LAUNCHER`; if it names the system's chooser, the first of `query-activities`. No such activity is a `CommandFailed`. Then `cmd activity start -W -S -n <component>`. `-S` stays although a launch follows a stop: after repeated crashes a plain start reaches the error dialog of the dead process (S-01), and the first launch of an open app must be a cold one. The start was accepted when `Starting:` is printed without an error.

**A start that gets no answer launched the app.** On Android 10 `-W` can wait for ever when the activity crashes while it starts: it did on the first launches after an install, and answered once the system had marked the process as bad. The system keeps the output of the command open while it waits, even after the command is killed. So the command is killed on the device after 10 s, which leaves no process behind, the host stops waiting after 12 s, and if the device still answers the result is `DONE` with a warning. The crash is for the sentinel; a launch never reports one.

**Stop and `is_running`.** `am force-stop <pkg>`; anything it prints is a failure. `pidof <pkg>`: no output means not running.

## Measurements
2026-12-11, test app of `fixtures/install-app/`, `aapt2` 2.20-14042983 (build-tools 36.1.0).

| | Android 17 (Pixel 10a, arm64, `user`) | Android 16 (x86_64 emulator, `user`) | Android 10 (x86_64 emulator, `userdebug`) |
|---|---|---|---|
| Install, single APK or 6 splits | 1.5–2.2 s | 0.3–1.7 s | 0.2–0.6 s |
| Launch | 0.6 s | 0.9–1.1 s | 0.6 s; 12 s when it crashes at its first start |
| Base only, density, ABI or feature ABI split missing, plain `adb` | `INSTALL_FAILED_MISSING_SPLIT` | `INSTALL_FAILED_MISSING_SPLIT` | `Success`; without base or density split the app crashes at launch |
| The same sets through the driver | refused before `adb` | refused before `adb` | refused before `adb` |
| Copy of the 6 files and reinstall | works | works | works |

The behaviour of Android 17 that S-02 left open is the one of Android 16: it refuses these incomplete sets. A whole install-time feature or asset pack left out was not tried on it.

**Android 11** (Samsung Galaxy A50, arm64): only the contract run on the device was made. 10 tests passed and one failed because an install did not end within 120 s; the cause was not looked into.

## Consequences
- Installing an APK needs the SDK build-tools, for `-a` and for any reinstall of a pulled set.
- The completeness check does not see a missing language split, feature or asset pack: nothing in the other files requires them. The check afterwards compares names and the version code, not contents, and cannot tell whether the app runs.
- An install cannot be interrupted: cancelling it leaves `adb` running until it ends or times out.
- A phone that checks or asks to confirm an install on its screen holds `adb` up, and the install fails when the time is over. The limit may prove short for slow phones: it comes from the Android 11 run above.
- An `adb` of another protocol version than the running server restarts it. Bombarda uses the one on `PATH`, which is also the one it starts the server with.
- An app that takes more than 10 s to draw is `DONE` like any other, with the warning.
- The wait for the first frame is an input to SM-1, which M3-12 evaluates.
- `list_apps` named the current user as `--user current`, which lists nothing on Android 10: found by the contract run, and fixed by amending [ADR-0037](0037-third-party-app-listing.md).
- Wiring `install` and `fetch_artifact` into a session is left to the task that builds the session loop (M3).

**Readings of the project documents**, where they disagree:
- The backlog says "in `-p` mode reinstall every file of `pm path`"; the specification (§2.A) says `-p` extracts the package for static analysis and uses the sessions already on the device, and never reinstalls. M2-6 builds the capability (pull every file, install that set with `-r`, which keeps data); the S-02 rule applies whenever a pulled set is reinstalled. Whether a `-p` session ever reinstalls is for whoever needs it.
- M3-3, "package extraction from device in `-p` mode", is `fetch_artifact`, done here; M3-3 keeps the wiring into the static mapper.
- The backlog puts app start and stop in M2-6, while the contract run on a device expected them in M3. The backlog is followed; `KillProcessCommand` stays in M3.
