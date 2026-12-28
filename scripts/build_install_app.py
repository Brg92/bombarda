# SPDX-License-Identifier: Apache-2.0
"""Rebuild the Android app the install tests use (`fixtures/install-app/`). Never runs in CI.

It needs an Android SDK (`ANDROID_HOME`) with the build-tools and platform named below, a JDK 17
or later on `PATH` and the bundletool jar of the pinned version, which it does not download:

    uv run python scripts/build_install_app.py --bundletool bundletool-all-1.18.3.jar

The app is built with `aapt2`, `javac`, `d8` and `bundletool` alone, from the sources of the
fixture and from the drawables and native libraries this script writes. With the same tools the
outputs are the same byte for byte. `dist/` holds the committed files, `build/` everything else.

It also writes what the tests of the `.apks` selection compare with: the `toc.pb` of a few other
bundles of the app and, for many device specs, what `bundletool extract-apks` takes from them.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

BUILD_TOOLS = "36.1.0"
PLATFORM = "android-36"
BUNDLETOOL_SHA256 = "a099cfa1543f55593bc2ed16a70a7c67fe54b1747bb7301f37fdfd6d91028e29"  # 1.18.3
MIN_SDK = "24"
TARGET_SDK = "36"

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "install-app"
SOURCES = FIXTURE / "src"
KEY = FIXTURE / "test-key.p12"
# A throwaway key that signs nothing but this app.
KEY_ALIAS = "bombarda-test"
KEY_PASSWORD = "bombarda-test"

# ABI: ELF class (1 is 32-bit, 2 is 64-bit), machine and flags.
ABIS = {
    "arm64-v8a": (2, 183, 0),
    "armeabi-v7a": (1, 40, 0x05000000),
    "x86_64": (2, 62, 0),
}
# Density folder: side of the square in pixels.
DENSITIES = {"mdpi": 48, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
_ZIP_TIME = (1980, 1, 1, 0, 0, 0)

SELECTIONS = FIXTURE.parent.parent.joinpath(
    "tests", "infrastructure", "platforms", "android", "apks_fixtures"
)

# The device specs the selections are recorded for.
SDKS = (19, 23, 24, 29, 34, 37)
ABI_LISTS = (
    ("arm64-v8a",),
    ("armeabi-v7a",),
    ("x86_64",),
    ("arm64-v8a", "armeabi-v7a", "armeabi"),
    ("x86_64", "arm64-v8a"),
)
SCREEN_DENSITIES = (160, 420, 440, 640)
LOCALE_LISTS = (("it-IT", "en-US"), ("de-DE",), ("he-IL", "id-ID"))
# The device of the archive that is built for one device only.
ONE_DEVICE = {"sdkVersion": 34, "supportedAbis": ["arm64-v8a"], "screenDensity": 420,
              "supportedLocales": ["it-IT"]}  # fmt: skip

_TEXTURES = {
    "optimizations": {
        "splitsConfig": {
            "splitDimension": [
                {
                    "value": "TEXTURE_COMPRESSION_FORMAT",
                    "suffixStripping": {"enabled": True, "defaultSuffix": "etc2"},
                }
            ]
        }
    }
}
_CONDITION = (
    '<dist:conditions><dist:device-feature dist:name="android.hardware.camera"/></dist:conditions>'
)


@dataclass(frozen=True)
class Extra:
    """A module added to the app: a feature without code, or an asset pack."""

    name: str
    delivery: str  # the element inside `dist:delivery`
    asset_pack: bool = False


@dataclass(frozen=True)
class Recipe:
    """One bundle of the app."""

    name: str
    min_sdk: str = MIN_SDK
    extras: tuple[Extra, ...] = ()
    languages: tuple[str, ...] = ()
    textures: bool = False


APP = Recipe("app")
# Install-time and on-demand content, and the two languages whose codes changed.
PACKS = Recipe(
    "packs",
    extras=(
        Extra("later", "<dist:on-demand/>"),
        Extra("pack", "<dist:install-time/>", asset_pack=True),
        Extra("laterpack", "<dist:on-demand/>", asset_pack=True),
    ),
    languages=("iw", "in"),
)
# A `minSdk` below 21 gives standalone APKs, targeted by ABI and density in the variant.
LOW_SDK = Recipe("lowsdk", min_sdk="19")
# What the selection refuses.
TEXTURED = Recipe("textures", textures=True)
CONDITIONAL = Recipe(
    "conditional", extras=(Extra("camera", f"<dist:install-time>{_CONDITION}</dist:install-time>"),)
)


@dataclass(frozen=True)
class Tools:
    aapt2: Path
    d8: Path
    android_jar: Path
    bundletool: Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rebuild the install test app.")
    parser.add_argument("--bundletool", type=Path, required=True, help="bundletool 1.18.3 jar")
    arguments = parser.parse_args(argv)
    tools = _tools(arguments.bundletool.resolve())

    work = FIXTURE / "build"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    bundle = _build_bundle(tools, APP, work)
    splits = _build_apks(tools, bundle, work / "app.apks")
    universal = _build_apks(tools, bundle, work / "universal.apks", "--mode=universal")

    dist = FIXTURE / "dist"
    shutil.rmtree(dist, ignore_errors=True)
    dist.mkdir()
    _extract(universal, "universal.apk", dist / "app.apk")
    _extract(splits, "splits/base-master.apk", dist / "base-master.apk")
    shutil.copy(splits, dist / "app.apks")
    sums = "".join(f"{_sha256(path)}  {path.name}\n" for path in sorted(dist.iterdir()))
    (FIXTURE / "SHA256SUMS").write_text(sums, encoding="utf-8")
    print(sums, end="")
    _record_selections(tools, bundle, splits, universal, work)
    return 0


def _record_selections(
    tools: Tools, bundle: Path, splits: Path, universal: Path, work: Path
) -> None:
    """Write the `toc.pb` of each archive and what `bundletool` takes from it for every spec."""
    spec = work / "one-device.json"
    spec.write_text(json.dumps(ONE_DEVICE), encoding="utf-8")
    archives = {
        "default": splits,
        "universal": universal,
        "onedevice": _build_apks(tools, bundle, work / "onedevice.apks", f"--device-spec={spec}"),
    }
    for recipe in (PACKS, LOW_SDK, TEXTURED, CONDITIONAL):
        folder = work / recipe.name
        folder.mkdir()
        built = _build_bundle(tools, recipe, folder)
        archives[recipe.name] = _build_apks(tools, built, work / f"{recipe.name}.apks")

    shutil.rmtree(SELECTIONS, ignore_errors=True)
    SELECTIONS.mkdir()
    refused = {TEXTURED.name, CONDITIONAL.name}  # `bundletool` takes these, the driver does not
    for name, archive in sorted(archives.items()):
        _extract(archive, "toc.pb", SELECTIONS / f"{name}.toc.pb")
        if name not in refused:
            _write_selections(tools, archive, SELECTIONS / f"{name}.json", work / f"{name}-out")


def _write_selections(tools: Tools, archive: Path, out: Path, work: Path) -> None:
    """One line per spec: the names of the files `bundletool` extracts, or null if it refuses."""
    specs = [
        {
            "sdkVersion": sdk,
            "supportedAbis": list(abis),
            "screenDensity": density,
            "supportedLocales": list(locales),
        }
        for sdk in SDKS
        for abis in ABI_LISTS
        for density in SCREEN_DENSITIES
        for locales in LOCALE_LISTS
    ]
    work.mkdir()

    def extract(index: int) -> list[str] | None:
        spec = work / f"{index}.json"
        spec.write_text(json.dumps(specs[index]), encoding="utf-8")
        taken = work / str(index)
        run = subprocess.run(
            [
                "java",
                "-XX:TieredStopAtLevel=1",
                "-jar",
                str(tools.bundletool),
                "extract-apks",
                f"--apks={archive}",
                f"--device-spec={spec}",
                f"--output-dir={taken}",
            ],
            capture_output=True,
            text=True,
        )
        if run.returncode == 0:
            return sorted(path.name for path in taken.rglob("*.apk"))
        if "IncompatibleDeviceException" not in run.stderr:
            raise SystemExit(f"bundletool failed on {archive.name}:\n{run.stderr}")
        return None

    with ThreadPoolExecutor(os.cpu_count()) as pool:
        taken = list(pool.map(extract, range(len(specs))))
    lines = [
        json.dumps({"spec": spec, "files": files}, separators=(",", ":"))
        for spec, files in zip(specs, taken, strict=True)
    ]
    out.write_text("[\n" + ",\n".join(lines) + "\n]\n", encoding="utf-8")
    print(f"{out.name}: {sum(files is not None for files in taken)} of {len(specs)} specs served")


def _tools(bundletool: Path) -> Tools:
    home = os.environ.get("ANDROID_HOME")
    if not home:
        raise SystemExit("ANDROID_HOME names no Android SDK")
    build_tools = Path(home) / "build-tools" / BUILD_TOOLS
    tools = Tools(
        aapt2=build_tools / "aapt2",
        d8=build_tools / "d8",
        android_jar=Path(home) / "platforms" / PLATFORM / "android.jar",
        bundletool=bundletool,
    )
    for needed in (tools.aapt2, tools.d8, tools.android_jar, tools.bundletool):
        if not needed.is_file():
            raise SystemExit(f"missing: {needed}")
    if _sha256(bundletool) != BUNDLETOOL_SHA256:
        raise SystemExit(f"{bundletool.name} is not the pinned bundletool 1.18.3")
    return tools


def _build_bundle(tools: Tools, recipe: Recipe, work: Path) -> Path:
    resources = work / "res"
    shutil.copytree(SOURCES / "res", resources)
    for density, side in DENSITIES.items():
        _write_png(resources / f"drawable-{density}" / "dot.png", side)
    for language in recipe.languages:
        folder = resources / f"values-{language}"
        folder.mkdir()
        shutil.copy(SOURCES / "res" / "values" / "strings.xml", folder)
    compiled = work / "res.zip"
    _run(tools.aapt2, "compile", "--dir", resources, "-o", compiled)

    generated = work / "gen"
    manifest = SOURCES / "AndroidManifest.xml"
    base = _link(tools, recipe, manifest, work / "base.proto.apk", "--proto-format", "--java",
                 generated, compiled)  # fmt: skip
    # `aapt2` cannot include an APK in the proto format, so the feature links against a binary one.
    include = _link(tools, recipe, manifest, work / "base.binary.apk", compiled)
    feature = _link(
        tools,
        recipe,
        SOURCES / "feature" / "AndroidManifest.xml",
        work / "feature.proto.apk",
        "--proto-format",
        "-I",
        include,
    )

    classes = work / "classes"
    sources = [*(SOURCES / "java").rglob("*.java"), *generated.rglob("R.java")]
    _run("javac", "-nowarn", "--release", "11", "-cp", tools.android_jar, "-d", classes, *sources)
    _run(tools.d8, "--min-api", recipe.min_sdk, "--lib", tools.android_jar, "--output", work,
         *sorted(classes.rglob("*.class")))  # fmt: skip

    textures = ("etc2", "astc") if recipe.textures else ()
    modules = [
        _module(work / "base.zip", base, work / "classes.dex", textures),
        _module(work / "feature.zip", feature, None),
        *(_extra_module(tools, recipe, extra, include, work) for extra in recipe.extras),
    ]
    bundle = work / "app.aab"
    options: list[str] = []
    if recipe.textures:
        config = work / "BundleConfig.json"
        config.write_text(json.dumps(_TEXTURES), encoding="utf-8")
        options.append(f"--config={config}")
    _run("java", "-jar", tools.bundletool, "build-bundle",
         f"--modules={','.join(map(str, modules))}", f"--output={bundle}", *options)  # fmt: skip
    return bundle


def _link(tools: Tools, recipe: Recipe, manifest: Path, out: Path, *extra: object) -> Path:
    _run(tools.aapt2, "link", "-I", tools.android_jar, "--manifest", manifest,
         "--min-sdk-version", recipe.min_sdk, "--target-sdk-version", TARGET_SDK,
         "--auto-add-overlay", "-o", out, *extra)  # fmt: skip
    return out


def _module(out: Path, linked: Path, dex: Path | None, textures: tuple[str, ...] = ()) -> Path:
    """Lay out one module as `bundletool build-bundle` expects it."""
    with zipfile.ZipFile(linked) as source, zipfile.ZipFile(out, "w") as module:
        for name in source.namelist():
            moved = "manifest/AndroidManifest.xml" if name == "AndroidManifest.xml" else name
            _add(module, moved, source.read(name))
        if dex is not None:
            _add(module, "dex/classes.dex", dex.read_bytes())
        for abi, (elf_class, machine, flags) in ABIS.items():
            library = _empty_library(elf_class, machine, flags)
            _add(module, f"lib/{abi}/lib{out.stem}.so", library)
        for texture in textures:
            _add(module, f"assets/textures#tcf_{texture}/image", texture.encode())
    return out


def _extra_module(tools: Tools, recipe: Recipe, extra: Extra, include: Path, work: Path) -> Path:
    kind = 'dist:type="asset-pack"' if extra.asset_pack else 'dist:title="@string/feature_title"'
    application = "" if extra.asset_pack else '<application android:hasCode="false"/>'
    removable = "" if extra.asset_pack else '<dist:removable dist:value="true"/>'
    delivery = extra.delivery
    if delivery == "<dist:install-time/>" and removable:
        delivery = f"<dist:install-time>{removable}</dist:install-time>"
    elif delivery.endswith("</dist:install-time>"):
        delivery = delivery.replace("</dist:install-time>", f"{removable}</dist:install-time>")
    feature = "" if extra.asset_pack else 'android:isFeatureSplit="true" android:versionCode="1"'
    manifest = work / extra.name / "AndroidManifest.xml"
    manifest.parent.mkdir()
    manifest.write_text(
        f"""<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android"
    xmlns:dist="http://schemas.android.com/apk/distribution"
    package="dev.bombarda.testapp" {feature} split="{extra.name}">
    <dist:module {kind}>
        <dist:delivery>{delivery}</dist:delivery>
        <dist:fusing dist:include="true"/>
    </dist:module>
    {application}
</manifest>
""",
        encoding="utf-8",
    )
    linked = work / f"{extra.name}.proto.apk"
    if extra.asset_pack:
        _run(tools.aapt2, "link", "--proto-format", "-I", tools.android_jar, "--manifest",
             manifest, "-o", linked)  # fmt: skip
        out = work / f"{extra.name}.zip"
        with zipfile.ZipFile(linked) as source, zipfile.ZipFile(out, "w") as module:
            _add(module, "manifest/AndroidManifest.xml", source.read("AndroidManifest.xml"))
            _add(module, f"assets/{extra.name}.txt", extra.name.encode())
        return out
    _link(tools, recipe, manifest, linked, "--proto-format", "-I", include)
    return _module(work / f"{extra.name}.zip", linked, None)


def _add(archive: zipfile.ZipFile, name: str, data: bytes) -> None:
    archive.writestr(zipfile.ZipInfo(name, _ZIP_TIME), data)


def _empty_library(elf_class: int, machine: int, flags: int) -> bytes:
    """The ELF header of a shared object with nothing in it.

    It gives `bundletool` and the package manager a file per ABI. It is never loaded.
    """
    identity = b"\x7fELF" + bytes((elf_class, 1, 1)) + bytes(9)
    if elf_class == 2:
        rest = struct.pack("<HHIQQQIHHHHHH", 3, machine, 1, 0, 0, 0, flags, 64, 56, 0, 64, 0, 0)
    else:
        rest = struct.pack("<HHIIIIIHHHHHH", 3, machine, 1, 0, 0, 0, flags, 52, 32, 0, 40, 0, 0)
    return identity + rest


def _write_png(path: Path, side: int) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    rows = (b"\x00" + b"\x20\x60\xc0" * side) * side
    header = struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows, 9))
        + chunk(b"IEND", b"")
    )


def _build_apks(tools: Tools, bundle: Path, out: Path, *extra: str) -> Path:
    _run("java", "-jar", tools.bundletool, "build-apks", f"--bundle={bundle}", f"--output={out}",
         f"--aapt2={tools.aapt2}", f"--ks={KEY}", f"--ks-pass=pass:{KEY_PASSWORD}",
         f"--ks-key-alias={KEY_ALIAS}", f"--key-pass=pass:{KEY_PASSWORD}", *extra)  # fmt: skip
    return out


def _extract(apks: Path, member: str, out: Path) -> None:
    with zipfile.ZipFile(apks) as archive:
        out.write_bytes(archive.read(member))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run(*command: object) -> None:
    subprocess.run([str(part) for part in command], check=True)


if __name__ == "__main__":
    sys.exit(main())
