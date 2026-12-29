# ADR-0046 — How the dummy app is built, and its M3 triggers

- **Status:** Accepted
- **Amended by:** ADR-0061
- **Date:** 2026-12-19
- **Originating open decision:** D-44

## Context
M3-11 builds `fixtures/dummy-app/`, the crash target of [ADR-0007](0007-test-target-app-in-repository.md), with the M3 entries of its [crash catalog](../../fixtures/dummy-app/CRASH-CATALOG.md) (INT-01, INT-02, INT-04, INT-05, DL-01, DL-02, ANR-01, NAT-01, LOW-01, LOW-02, FLOOD-01) and the precision control CTRL-01. It also records golden logcat samples for the sentinel (M3-4).

ADR-0007 and the catalog's "App requirements" table describe a Kotlin/Gradle project with Views, Compose and WebView screens, a `debug` and an R8 `release` variant, and prebuilt APKs published as release assets. M2 built another fixture, [`fixtures/install-app/`](../../fixtures/install-app/README.md), in a different way: Java sources, a standard-library Python script driving the SDK tools, the APK committed with its checksums, a throwaway key, no third-party code and no CI job. No M3 entry needs Compose, WebView or Kotlin. Compose first appears with COMP-01 in M4, WebView and the canvas screen in M5, the R8 variant in M6.

Measured on the maintainer's machine (Linux x86_64): build-tools 36.1.0, platform `android-35`, NDK r30 (`30.0.16248370`, installed for this task), OpenJDK 21.0.8. Verified on two emulators with no accounts: Android 16 (`BE4B.251210.005`, Google Play image, user build, booted `-read-only`) and Android 10 (`QSR1.211112.011`, `google_apis` image, userdebug build), the same images as [S-01](../05-spikes.md#s-01--asynchronous-logcat).

## Options considered
1. **Java on framework APIs, built by a standard-library script** (`aapt2`, `javac`, `d8`, NDK `clang`, `zipalign`, `apksigner`), APK committed: no Gradle, no Kotlin standard library, no AndroidX, offline and byte-reproducible; the approach of `install-app`. Compose and Kotlin will need Gradle later.
2. **Kotlin/Gradle now**, as ADR-0007 says: matches the long-term plan, but brings a committed Gradle wrapper jar, downloads at build time, AGP and Kotlin versions to pin, a Dependabot surface and output that is not byte-reproducible, for screens M3 does not need.
3. For NAT-01, a **prebuilt `.so` committed** instead of compiling the C source: no NDK needed to rebuild, but a binary whose provenance a reviewer cannot check.

## Decision
The M3 dummy app is Java on framework APIs alone plus one C file, built by `scripts/build_dummy_app.py` with the pinned SDK tools and NDK, and its single universal APK is committed with its SHA-256; this amends ADR-0007, and Gradle and Kotlin are reconsidered when the first Compose entry (COMP-01, M4) is built.

**a. Build.**
- Package `dev.bombarda.dummy`, `minSdk` 26 and `targetSdk` 35 as the catalog says, compiled against `android-35`, debuggable (the catalog's `debug` variant), explicit `android:exported` on every component, no permission.
- `javac --release 11`, `d8` in its default debug mode (stack traces keep file names and lines), `aapt2 link --debug-mode`.
- Every entry of the APK is stored uncompressed with a fixed time; `.so` files are aligned to 16 KB (`zipalign -P 16`); APK Signature Scheme v2 and v3 only, with an RSA throwaway key. The bytes therefore depend on the tools and the JDK only, not on the zlib of the machine: two builds in a row gave the same SHA-256. The APK is 61,857 bytes.
- The script checks the pinned build-tools, platform and NDK and a JDK 17 or later, downloads nothing and never runs in CI.

**b. Native code (NAT-01).** `src/jni/nat01.c`, compiled for `arm64-v8a` and `x86_64` with `-O2 -fno-delete-null-pointer-checks -ffile-prefix-map=... -Wl,--build-id=none -Wl,-z,max-page-size=16384`. The pointer is a volatile global. The script disassembles the function and fails unless its last instruction before `ret` is the 32-bit read through the pointer into the return register: clang compiles a plain `return *(int *)0;` at `-O2` to a bare `ret`, with no read at all. The library is loaded only when the button is pressed. Measured: `SIGSEGV`, `SEGV_MAPERR`, fault address 0, with the frame in `libdummy.so`, on both emulators (x86_64). The arm64 library, run through the Android 16 emulator's arm64 translation, gave the same signal, code and address, but the dump shows the translator's frames (`ABI: 'x86_64'`, `/memfd:exec`); a native arm64 dump is not verified.

**c. Components and triggers.** Each crash site crashes only on its catalogued trigger and handles any other input quietly, so the intent fuzzer and blind navigation find nothing outside the catalog. Exceptions the app throws itself carry the catalog ID in their message.

| ID | Component (exported) | Trigger | Exception (both versions) |
|---|---|---|---|
| INT-01 | `ProfileActivity` (yes) | no String extra `name` | `NullPointerException` (on `String.trim()`), wrapped in `RuntimeException: Unable to start activity` |
| INT-02 | `LabelActivity` (yes) | extra `label` of another type (`--ei label 7`); the app casts the raw `Bundle.get()` value | `ClassCastException: java.lang.Integer cannot be cast to java.lang.String`; a missing extra does not crash |
| CTRL-01 | `SafeProfileActivity` (yes) | the extras of INT-01 and INT-02: none, wrong types, empty | none |
| INT-04 | `SyncService` (yes, filter `dev.bombarda.dummy.action.SYNC`) | start without an action, **with the app in the foreground** | `NullPointerException` (on `String.equals`); any action, valid or not, does not crash |
| INT-05 | `ImportActivity` (yes, `VIEW` `dummy://import`) | a path segment without `=` | `dev.bombarda.dummy.MalformedDummyUriException: INT-05: ...`; no data or `key=value` segments do not crash |
| DL-01 | `ItemActivity` (yes, `VIEW` `BROWSABLE` `dummy://item`) | non-numeric id | `NumberFormatException: For input string: "abc"` |
| DL-02 | `ItemActivity` | `dummy://item` without a segment | `java.lang.IndexOutOfBoundsException`, without a message, thrown by `Uri$PathSegments.get` |
| ANR-01 | button on `MainActivity` (launcher) | main thread sleeps 10 s; two key events during the block | ANR (`am_anr`, `ANR in dev.bombarda.dummy`) |
| NAT-01 | button | null read in native code | `SIGSEGV` / `SEGV_MAPERR` at address 0 |
| FLOOD-01 | button | four threads log without pause, the main thread throws 0.5 s later | `IllegalStateException: FLOOD-01: ...`; `am_crash` always, stack sometimes missing |
| LOW-01, LOW-02 | `DummyApplication.onCreate` | every start of the process | one caught exception logged with `Log.e` under tag `Dummy`; exactly one StrictMode disk-read report |

ANR-01, NAT-01 and FLOOD-01 have no exported trigger on purpose: they are found by the sentinel during blind navigation, and an exported trigger would add an intent surface that changes what M3-10 expects. From adb they are reached by tapping the centre of the button's bounds read from `uiautomator dump` (stable resource ids `anr_01`, `nat_01`, `flood_01`).

**INT-04 trigger, measured.**

| Command | Android 16 | Android 10 |
|---|---|---|
| launch the app, then `am startservice -n dev.bombarda.dummy/.SyncService` | crash; the system restarts the crashed service after 1 s for the start it never completed, which crashes again (two identical `am_crash`), and schedules a third start 30 min later | crash; the process stays behind the crash dialog and the restart is scheduled only when it dies (8 s) |
| same, with `-a dev.bombarda.dummy.action.SYNC` or another action | no crash | no crash |
| `am startservice` with the app in the background | refused by the caller: `Error: app is in background uid null`, no crash | same |
| `am start-foreground-service` without an action | crash, twice as above | crash |
| `am start-foreground-service` with a valid action | crash: `ForegroundServiceDidNotStartInTimeException`, because the service never calls `startForeground` | crash: `RemoteServiceException` with the same message |

The intent fuzzer (M3-6) must start a service the way the first row does: bring the app to the foreground, then `am startservice`. It must not use `start-foreground-service`, which crashes on every valid input of a service that does not call `startForeground`. Calling `startForeground` would need a foreground service type and its permission with `targetSdk` 35. The null intent of the catalog's "Null Intent or missing action" (a `START_STICKY` restart) cannot be sent from adb; the service returns `START_NOT_STICKY`, so the missing action is the only trigger.

**ANR-01 trigger, measured.** An input ANR needs an event waiting more than 5 s behind one the app has not finished. On Android 10, `input` waits until the app has handled its event, so two `input` commands in a row reach the app one after the other and raise no ANR. The two key events must be sent at once:

```bash
adb -s <serial> shell 'input keyevent KEYCODE_BACK & sleep 1; input keyevent KEYCODE_BACK &'
```

This raises the ANR on both versions; on Android 16 one key event is enough. On Android 10, `am start -W` never returns when the started activity crashes during launch, so the activity triggers are written without `-W`. Android 10 also keeps the "keeps stopping" dialog on screen after `pm clear`, and it covers the launcher buttons until it is closed.

**FLOOD-01, measured.** The live stream was read as the sentinel reads it (`-T`, not `-d`), and the `crash` buffer was dumped after each try. On Android 16, clean try 3 of 20 had no stack in the stream nor in the `crash` buffer, while `am_crash` was there; on Android 10, try 1. The stack never reached the log daemon, as S-01 saw. A first run on Android 16, with stray readers still attached, lost it at try 5 and was discarded.

**d. Golden samples.** Recorded with the committed APK on both emulators, after `pm clear`, as a live stream started with `-T <device time>` just before the trigger: `tests/golden/android/logcat/{android16,android10}/dummy-<type>-{stream,events}.log`, where `<type>` is `low`, `java` (INT-01), `native` (NAT-01), `anr` (ANR-01), `flood` (FLOOD-01 without a stack) and `other-app` (INT-01 while `dev.bombarda.testapp` is in the foreground, a crash of another app for a sentinel watching the test app, which M3-4 asked for). 24 files, 610 KB in all, the largest 82 KB. The flood streams keep every line from the reader start to 6 s after `am_crash`, but only the first and last 100 of the flood lines (about 134,500 on Android 16 and 14,900 on Android 10). The manifest gets a `task` key, used instead of `spike` for samples recorded by a backlog task, and a test that every entry has exactly one of the two.

**e. Layout.** `fixtures/dummy-app/`: `CRASH-CATALOG.md`, `README.md` (triggers and versions verified), `src/` (manifest, Java, `jni/`, resources), `test-key.p12` (throwaway key, password `bombarda-test`), `dist/dummy.apk`, `SHA256SUMS`. `scripts/build_dummy_app.py` is independent of `scripts/build_install_app.py`: the latter is mostly about bundletool, and sharing code would risk changing the install app's bytes. `tests/test_dummy_app_fixture.py` checks the checksum and a 300 KB size limit.

## Consequences
- **Inconsistencies recorded, not resolved silently:**
  - ADR-0007 says Kotlin/Gradle and prebuilt APKs as release assets; the M3 app is Java built by a script, and its APK is committed. ADR-0007 is marked "Amended by ADR-0046" and the catalog's requirements table says which values hold for M3.
  - ADR-0007 gives the app its own CI build job; there is none yet: the CI build job and the nightly emulator job belong to M3-15 ([ADR-0017](0017-ci-pipeline.md)).
  - The catalog's INT-04 "Null Intent" cannot be sent from adb, and its trigger depends on the app being in the foreground (table above).
  - The catalog says each test starts from a clean app state, but LOW-01 and LOW-02 fire at every start of the process, whichever component starts it: every crash sample and every run holds them. M3-4 and M3-10 must expect them once per process start.
  - One INT-04 trigger gives two crashes on Android 16 (the service restart): the end-to-end test must count it once after deduplication (M3-5), and `pm clear` or a force-stop cancels the later restart.
- Rebuilding needs the NDK `30.0.16248370` besides build-tools 36.1.0 and `android-35`; changing any of them, or the JDK major version, may change the bytes, and the APK and `SHA256SUMS` are then committed again.
- M4 must revisit the build for COMP-01 (Compose needs Kotlin, Gradle and AndroidX) and decide then whether the app moves to Gradle or gains a second module; M5 adds the WebView and canvas screens, M6 the R8 variant and its `mapping.txt`. New screens get new buttons on the launcher; nothing is renamed.
- Not verified: Android 17 (no phone check was run), a native arm64 tombstone, Android 11 to 15.
