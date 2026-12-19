# ADR-0047 — How the static mapper reads an APK

- **Status:** Accepted
- **Date:** 2026-12-19
- **Originating open decision:** D-45

## Context
Backlog tasks M3-1 and M3-2 implement the `StaticAnalyzer` port for Android: from an `AppArtifact` (a base and its splits) the analyzer fills every field of `AppMetadata` without running the app. It finds the entry points the Intent fuzzer will call (M3-6), the code namespaces that crash deduplication uses (M3-5), and the UI stacks that tell the navigator when the UI tree will be poor ([ADR-0016](0016-llm-input-text-first.md)).

The specification names `androguard` and `aapt2` for this (§3, Android Platform Layer). `aapt2` is already required: the install reads manifests with it, `doctor` checks it, and there is exactly one lookup for it ([ADR-0042](0042-milestone-2-hardening.md)). Three runtime dependencies are allowed today, and each one must pass [ADR-0031](0031-runtime-dependency-licenses.md).

Measured on 2026-12-19:

- `aapt2` 2.20-14042983 (build-tools 36.1.0). `dump xmltree` prints every element as `E:`, its attributes as `A:` two spaces deeper and its children four spaces deeper; a namespace declaration `N:` adds two spaces. A string is printed as `"value" (Raw: "value")` and may hold line breaks; a resource reference as `@0x7f020000`; a number or boolean as a bare token, followed by `(Raw: "…")` in a proto APK of bundletool. `dump resources` prints the value of each configuration as `(qualifiers) value`, the default one as `() value`, strings in quotes and booleans as `true` or `false`.
- `androguard` 4.1.4 resolves to **37 packages** on Python 3.11, among them `ipython`, `sqlalchemy`, `alembic`, `cryptography`, `lxml`, `networkx`, `pydot`, `loguru` and `click`. The whole runtime tree of Bombarda is 26 packages today.
- `aapt2 link` does not expand relative class names (`.MainActivity`), and the install test app keeps them as written. Every built manifest has a `package` attribute.

## Options considered
**a. Reading an APK**

1. **`aapt2 dump xmltree` for each manifest, `zipfile` for the list of files, and a minimal DEX reader** of the string table, in the standard library. No new dependency; static analysis needs `aapt2`, which an install already needs. We own a small parser of a text format and of the DEX header.
2. **`androguard`** — manifest and DEX read in Python, with no external binary, at the price of 37 packages to license-check, keep updated and load, most of them for features this task does not use (shell, database, graphs).

**b. A bundletool `.apks`** — refuse it, because without a device spec the analyzer cannot know which splits an install takes; or read the base master and every install-time split (the union of the ABIs).

**c. Resource references in the manifest** — resolve them with `aapt2 dump resources`, or drop the value and log it.

**h. Making the analyzer** — add `static_analyzer()` to `PlatformFactory` now, or wait until a session uses it.

## Decision
**Option 1 of a**, `.apks` refused, references resolved with the default configuration, and `static_analyzer()` added to the port.

### Reading
- `xmltree.py` parses the output of `aapt2 dump xmltree` into a small tree of elements: name, line, attributes (namespace URI, name, resource id, value and kind of value: string, reference, attribute reference or literal) and children. It is pure and refuses output it does not understand. `apk.py` is not moved onto it in this change.
- An `android:` attribute is matched by its resource id when it has one, else by namespace and name, as the platform reads it.
- Every file of the artifact is read: the base and each split. The base must have no `split` attribute; every split must have one and the package of the base. Components of feature splits join those of the base; ABI splits bring native libraries. A feature split may declare again a component of the base: a split set pulled from a phone in [S-02](../05-spikes.md#s-02--split-apks) declares 67 components both in the base and in a feature split, all identical. A component is therefore kept once, with its first declaration in the order of the artifact, the base first; a later declaration that differs is logged.
- A file that is a bundletool archive (`toc.pb` and no manifest) is refused, naming the reason. The analysis of an app installed from one is the set that `fetch_artifact` pulls from the device after the install, which is exactly what is installed (M3-8).
- A reference `@0x…` in an attribute that is read is resolved with one `aapt2 dump resources` of each file whose manifest has one, plus the base, taking the default-configuration value `()`. A reference that is still unknown, or a value over several lines, is dropped and logged; a boolean that cannot be resolved takes its default.

### Entry points
One `EntryPoint` for each `activity`, `activity-alias`, `service`, `receiver` and `provider` directly under `application`. An alias is an activity under the alias name.

- **Class name:** as `aapt2` prints it; a name that starts with `.` gets the `package` in front, a name without a dot gets `package.` in front. Every `ComponentName` has the app's package, whatever the package of the class.
- **Exported:** `android:exported` when present. Otherwise `true` when the component has an `intent-filter`, else `false`, except a provider, which is exported when the target API level is 16 or lower. A missing attribute with filters is refused by the platform from target 31; the analyzer reads the APK as it is and applies the same default. A component disabled with `android:enabled="false"`, or under a disabled `application`, is kept and is not exported: it can be enabled at runtime, and the fuzzer skips what is not exported.
- **Actions:** every `action` of every filter, without duplicates, in order of first appearance.
- **Permission:** the component's `android:permission`, else, for a provider, its `readPermission`, else the `application`'s `android:permission`. `writePermission` is not kept: the domain has one field, and reading is what a caller tries first.
- **Categories and MIME types** are not kept. The fuzzer sends explicit intents (`am start -n … -a … -d …`), which do not go through filter matching; the domain does not change.
- **Deep links.** For each filter, as Android combines them: every scheme × every authority (host and port of one `data` element) × every path of the same filter. One string for each combination:

  | In the filter | Written as |
  |---|---|
  | scheme only | `scheme:` |
  | scheme and host, no path | `scheme://host` or `scheme://host:port` |
  | `path` | `scheme://host/path` (the path as given) |
  | `pathPrefix` | `scheme://host/prefix*` |
  | `pathSuffix` | `scheme://host*suffix` |
  | `pathPattern`, `pathAdvancedPattern` | `scheme://host` followed by the pattern as given |

  A filter without a scheme gives no deep link; a port without a host is ignored, as the platform does. Every filter with a scheme counts, not only `BROWSABLE` ones, since `adb` reaches the others too. The links of a component are sorted, so their order does not depend on the order of the `data` elements. A path whose own text holds `*` cannot be told from a prefix or a suffix; the fuzzer treats `*` as "any text".

### The other fields
- `version_name` and the long `version_code` (`versionCodeMajor << 32 | versionCode`, as `apk.py` computes it) from the base. A missing `versionCode` is 0, as the platform installs it; the install still refuses it (`apk.py`).
- `target_api_level`: `uses-sdk targetSdkVersion`, else `minSdkVersion`, else 1. A preview codename counts as 10000, the platform's `CUR_DEVELOPMENT`.
- `debuggable`: `application android:debuggable`, default `false`.
- `permissions`: `uses-permission`, `uses-permission-sdk-23` and `uses-permission-sdk-m` of every file, without duplicates, sorted.
- `native_libraries`: the file names of `lib/<abi>/<name>.so` of every file, without the ABI, without duplicates, sorted.
- `namespaces`: the manifest package, plus the package of the `application` class and of the launcher activity (the target of an alias) when they differ, leaving out the packages of known libraries (`android.`, `androidx.`, `com.android.`, `com.google.android.`, `com.google.firebase.`, `com.facebook.react.`, `io.flutter.`, `kotlin.`, `kotlinx.`, `java.`, `javax.`) and a package already covered by a shorter one. Sorted.

### UI stacks (M3-2)
Pure rules over the names of the files in every zip, the native libraries and a few marks found in the DEX string tables. An app can have several stacks.

| Stack | Seen when | What can fool it |
|---|---|---|
| `FLUTTER` | `lib/*/libflutter.so`, or a file under `assets/flutter_assets/` | A Flutter module embedded in one screen of a native app is still reported as Flutter. |
| `REACT_NATIVE` | `libreactnativejni.so` or `libreactnative.so`, or `assets/index.android.bundle`, or a DEX type under `Lcom/facebook/react/` | `libhermes.so` alone is not enough: Hermes is used outside React Native. R8 can rename the classes; the libraries stay. |
| `COMPOSE` | a file `META-INF/androidx.compose.ui*.version`, or a DEX type under `Landroidx/compose/ui/` | R8 renames library classes and a packaging rule can strip `META-INF`; an app with both removed is not seen. A library that ships Compose for one screen makes the whole app Compose. |
| `WEBVIEW` | a DEX reference to `Landroid/webkit/WebView;` | A framework class, so R8 cannot rename it. It often comes from an SDK (ads, sign-in): it means "may show a WebView", not "is built on one". |
| `CUSTOM_DRAWN` | `libunity.so`, `libgdx.so`, `libcocos2d*.so`, `libgodot_android.so`, `libUE4.so`, `libUnreal.so` | Other engines and canvas-only apps are not recognised. |
| `VIEWS` | at least one activity, and none of `FLUTTER`, `REACT_NATIVE`, `CUSTOM_DRAWN`, `COMPOSE` | A Compose app that still has View screens is reported without `VIEWS`; both give a rich UI tree, so the navigator does not decide differently. |
| `UNKNOWN` | nothing above applies (for instance no activity) | — |

### The DEX reader and its limits
Only the header and the string table of each `classes*.dex` of every file are read: magic `dex\n03[5-9]\0` or `dex\n04[01]\0`, little-endian tag, `string_ids_size` and `string_ids_off`, then each string as a ULEB128 length and MUTF-8 bytes up to their zero byte. The code is never decoded. Every offset is checked against the size of the file; a malformed DEX fails the analysis, naming the file.

No other entry of a zip is opened: only their names are read. Against hostile or very large files:

| Limit | Value | Beyond it |
|---|---|---|
| Size of one DEX | 64 MiB | its DEX signals are skipped, with a warning |
| Strings in one DEX | 1,048,576 | its DEX signals are skipped, with a warning |
| DEX bytes actually read, whole artifact | 1 GiB | the remaining DEX files are skipped, with a warning; the size of the app does not count |
| Entries of one zip | 200,000 | the analysis fails |

A DEX is read with a bounded read, so a size declared by the zip that lies costs no more than the limit. In the four split sets pulled from a phone in S-02 (510 MiB of DEX in 72 files), the largest DEX is 14.4 MiB and the largest string table 84,624 strings.

### Errors and determinism
A missing file, a file that is not a zip, one without `AndroidManifest.xml`, a `.apks`, `aapt2` missing or failing, output that cannot be parsed, a malformed DEX, too many entries, a split of another app or a second base, and a domain invariant broken while building `AppMetadata` all raise `AnalysisFailed`, with one line that names the file. Text that comes from the file is escaped onto one line. A missing `aapt2` names the build-tools and `bombarda doctor`, as the install does.

The same artifact gives an equal `AppMetadata`: entry points are sorted by class name and kind, and every other tuple is sorted or in an order fixed by the manifest.

### The platform factory
`PlatformFactory.static_analyzer()` returns the analyzer of the platform, the same one at every call, and making it starts no process ([ADR-0036](0036-composition-root-and-platform-factory.md)). Nothing calls it yet: the session loop does (M3-8).

## Consequences
- **Checked on this host, with no device:** the analyzer read the 1,159 artifacts of the 5,537 APK files kept from the spikes (the four split sets pulled from a phone, the S-07 test apps, and the many builds of the install test app) in 19 s, without a failure or a limit reached. The pulled sets and the test apps gave the stacks expected of them, with the limits written above: a Compose app that also has View screens is reported as Compose, and WebView comes with the libraries of most apps.
- **Deviation from the specification:** `androguard` (and `lxml`, listed with it in the Android Platform Layer) is not used; the static analysis needs `aapt2`, as the install does. Adding it later stays possible behind the same port.
- **Navigation graphs are not read.** Specification §3 also asks for declarative navigation graphs (Jetpack Navigation XML), which neither M3-1 nor M3-2 lists. `declared_destinations` stays empty. A navigation graph is a compiled resource whose file name R8 often shortens, so it is a task of its own; it is proposed as a backlog follow-up.
- **Placeholders such as `dummy://item/{id}`**, which the docstring of `EntryPoint.deep_links` and DL-01 show, cannot come from a manifest: a filter has no placeholder. They appear only once navigation graphs (`<deepLink app:uri=…>`) are read. Until then the Dummy app's link is written `dummy://item` with its path or prefix.
- `namespaces` misses code obfuscated into short packages and an app whose code namespace differs from its `applicationId` without an `application` class or launcher activity in the code namespace.
- The stack heuristics see what is packaged, not what is shown: a library can bring Compose or WebView into an app that never shows them.
- Follow-ups: read navigation graphs; analyze the pulled set of an app installed from `.apks` (M3-8, with M3-3); move `apk.py` onto `xmltree.py`; keep categories and MIME types if the fuzzer ever sends implicit intents; consolidate the one-line escaping helper of the Android adapter with `config.one_line` (M3-18).
