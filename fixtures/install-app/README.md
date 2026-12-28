# Install test app

A tiny Android app, `dev.bombarda.testapp`, that the tests of the device driver install, start and stop
(backlog M2-6). It is not the crash target of [ADR-0007](../../docs/adr/0007-test-target-app-in-repository.md),
which lives in `fixtures/dummy-app/`.

It is one activity with an empty, focused text field, written without any library, plus one
install-time feature. Its bundle has ABI, density and language splits. The activity loads a drawable
that exists only in the density folders, so an install without its density split crashes at launch,
as [S-02](../../docs/05-spikes.md#s-02--split-apks) saw.

| Path | What it is |
|---|---|
| `src/` | Manifests, the activity and the strings. |
| `test-key.p12` | **Throwaway test key** (password `bombarda-test`). It signs nothing but this app. |
| `dist/app.apk` | The universal APK: the whole app in one file. |
| `dist/base-master.apk` | The base split alone: an incomplete set, which must be refused. |
| `dist/app.apks` | The archive with every split, which the device test of [ADR-0059](../../docs/adr/0059-apks-device-test.md) installs. |
| `SHA256SUMS` | The checksums of `dist/`; a test compares them. |

## Rebuilding

```bash
uv run python scripts/build_install_app.py --bundletool <path to bundletool-all-1.18.3.jar>
```

It needs `ANDROID_HOME` with build-tools 36.1.0 and the platform `android-36`, a JDK 17 or later and
the [bundletool 1.18.3](https://github.com/google/bundletool/releases/tag/1.18.3) jar, whose
checksum it verifies. It downloads nothing and never runs in CI. The drawables and the native
libraries (an ELF header with nothing in it, one per ABI) are written by the script, so there is no
NDK and no binary source. The same tools give the same bytes.

`build/` (not committed) holds the bundle and what is taken from it into `dist/`.

## The selections of `.apks`

The same run writes `tests/infrastructure/platforms/android/apks_fixtures/`, which the tests of
[ADR-0041](../../docs/adr/0041-apks-split-selection.md) compare with: the `toc.pb` of archives of the
app (as is; universal; built for one device; with install-time and on-demand features and asset packs;
with a `minSdk` of 19; with texture targeting; with a conditional module) and, one line per device
spec, the files `bundletool extract-apks` takes from them, or `null` where it refuses the device.
