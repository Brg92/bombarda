# Dummy app

`dev.bombarda.dummy`, the crash target of [ADR-0007](../../docs/adr/0007-test-target-app-in-repository.md):
an Android app that crashes in the known ways listed in [CRASH-CATALOG.md](CRASH-CATALOG.md). It holds
the M3 entries (INT-01, INT-02, INT-04, INT-05, DL-01, DL-02, ANR-01, NAT-01, LOW-01, LOW-02,
FLOOD-01) and the precision control CTRL-01. How it is built and why is recorded in
[ADR-0046](../../docs/adr/0046-dummy-app-build-and-triggers.md).

It is Java on framework APIs alone plus one C file: no library, no permission. Each crash site
crashes only on its catalogued trigger and handles any other input quietly.

| Path | What it is |
|---|---|
| `CRASH-CATALOG.md` | The specification: every entry with its ID, trigger and expected exception. |
| `src/` | The manifest, the Java sources, the C source of NAT-01 (`jni/`) and the resources. |
| `test-key.p12` | **Throwaway test key** (password `bombarda-test`). It signs nothing but this app. |
| `dist/dummy.apk` | The universal, debuggable APK (`arm64-v8a` and `x86_64`), `minSdk` 26, `targetSdk` 35. |
| `SHA256SUMS` | The checksum of `dist/`; a test compares it. |

## Rebuilding

```bash
uv run python scripts/build_dummy_app.py
```

It needs `ANDROID_HOME` with build-tools 36.1.0, the platform `android-35` and the NDK
`30.0.16248370` (`android sdk install "ndk;30.0.16248370"`), and a JDK 17 or later. It downloads
nothing and never runs in CI. Every entry of the APK is stored uncompressed, so the same tools and
JDK give the same bytes (the committed APK was built with OpenJDK 21). `build/` (not committed)
holds the intermediate files. The script fails if the compiler did not keep the null read of
NAT-01.

## Triggers

`<serial>` is the device. Start every check from a clean state:

```bash
adb -s <serial> install -r fixtures/dummy-app/dist/dummy.apk
adb -s <serial> shell pm clear dev.bombarda.dummy
```

**Every start of the process logs LOW-01 and LOW-02**, whichever component starts it: one
exception caught and logged at error level under the tag `Dummy`, and one StrictMode disk-read
report. Every crash sample holds them.

| ID | Command | Expected |
|---|---|---|
| INT-01 | `adb -s <serial> shell am start -S -n dev.bombarda.dummy/.ProfileActivity` | `NullPointerException` |
| INT-02 | `adb -s <serial> shell am start -S -n dev.bombarda.dummy/.LabelActivity --ei label 7` | `ClassCastException` |
| CTRL-01 | `adb -s <serial> shell am start -S -n dev.bombarda.dummy/.SafeProfileActivity --ei name 7 --ei label 7` (also without extras, or with `--es name "''"`) | no crash: an error is shown |
| INT-04 | `adb -s <serial> shell am start -S -W -n dev.bombarda.dummy/.MainActivity`, then `adb -s <serial> shell am startservice -n dev.bombarda.dummy/.SyncService` | `NullPointerException` |
| INT-05 | `adb -s <serial> shell am start -S -a android.intent.action.VIEW -d dummy://import/nokeyvalue` | `dev.bombarda.dummy.MalformedDummyUriException` |
| DL-01 | `adb -s <serial> shell am start -S -a android.intent.action.VIEW -d dummy://item/abc` | `NumberFormatException` |
| DL-02 | `adb -s <serial> shell am start -S -a android.intent.action.VIEW -d dummy://item` | `java.lang.IndexOutOfBoundsException` (no message) |
| ANR-01 | launch, tap `anr_01`, then within 10 s: `adb -s <serial> shell 'input keyevent KEYCODE_BACK & sleep 1; input keyevent KEYCODE_BACK &'` | ANR |
| NAT-01 | launch, tap `nat_01` | `SIGSEGV`, `SEGV_MAPERR`, fault address 0 |
| FLOOD-01 | launch, tap `flood_01` | `IllegalStateException: FLOOD-01: ...`; the stack may be missing from the log, `am_crash` is not |
| LOW-01, LOW-02 | `adb -s <serial> shell am start -S -W -n dev.bombarda.dummy/.MainActivity` | the two lines described above |

Valid input does not crash: `dummy://item/42`, `dummy://import/a=1`, `LabelActivity` without
extras, `ImportActivity` and `ItemActivity` without data, and `SyncService` with any action
(`-a dev.bombarda.dummy.action.SYNC`).

Notes on the triggers:

- **Activities** are started without `-W`: on Android 10, `am start -W` never returns when the
  activity crashes during launch. The crash is reported as `RuntimeException: Unable to start
  activity`, caused by the exception above; `am_crash` names the cause.
- **INT-04** needs the app in the foreground: `am startservice` for an app in the background is
  refused by the caller (`Error: app is in background uid null`), which is not a crash. On
  Android 16 the system restarts the crashed service after 1 s for the start it never completed,
  so one trigger gives two identical crashes, and it schedules a third start 30 minutes later;
  `pm clear` or `am force-stop` cancels it. Do not use `am start-foreground-service`: with a valid
  action it crashes too (`ForegroundServiceDidNotStartInTimeException`), because the service never
  calls `startForeground`. The catalog's "null Intent" cannot be sent from adb.
- **ANR-01**: an input ANR needs a second event waiting behind one the app has not finished. On
  Android 10, `input` waits until the app has handled its event, so the two key events must be
  sent at once, as above. On Android 16 one key event is enough.
- **ANR-01, NAT-01 and FLOOD-01 are buttons on purpose**, with no exported trigger: the sentinel
  finds them during blind navigation, and the intent fuzzer must not reach them. On Android 10,
  close the "keeps stopping" dialog of an earlier crash first: it survives `pm clear` and covers
  the buttons. To tap a button by its id:

```bash
tap() {  # tap <serial> <id>: tap the centre of a view of the dummy app
  adb -s "$1" shell uiautomator dump /sdcard/window.xml >/dev/null
  set -- "$1" $(adb -s "$1" exec-out cat /sdcard/window.xml \
    | grep -o "resource-id=\"dev.bombarda.dummy:id/$2\"[^>]*bounds=\"[^\"]*\"" \
    | grep -o 'bounds="[^"]*"' | grep -oE '[0-9]+')
  adb -s "$1" shell input tap $(( ($2 + $4) / 2 )) $(( ($3 + $5) / 2 ))
}
adb -s <serial> shell am start -S -W -n dev.bombarda.dummy/.MainActivity
tap <serial> nat_01
```

## Versions verified

Each entry was run once on each emulator with the committed APK, after `pm clear`; CTRL-01 and
the valid inputs above were run as well.

| ID | Android 16 emulator | Android 10 emulator | Android 17 |
|---|---|---|---|
| INT-01, INT-02, INT-05, DL-01, DL-02 | crash as expected | crash as expected | not verified |
| CTRL-01 and valid inputs | no crash | no crash | not verified |
| INT-04 | crash, twice (service restart) | crash | not verified |
| ANR-01 | ANR | ANR (two key events at once) | not verified |
| NAT-01 | `SEGV_MAPERR` at 0 (x86_64; arm64 through translation too) | `SEGV_MAPERR` at 0 (x86_64) | not verified |
| FLOOD-01 | stack missing at try 3 of 20 | stack missing at try 1 of 20 | not verified |
| LOW-01, LOW-02 | one line each | one line each | not verified |

Emulators: Android 16 `BE4B.251210.005` (Google Play image, user build, booted `-read-only`) and
Android 10 `QSR1.211112.011` (`google_apis` image, userdebug build), both x86_64 and without
accounts. The golden samples recorded with them are in
[tests/golden/android/logcat/](../../tests/golden/android/MANIFEST.toml) (`dummy-*`).
