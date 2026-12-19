# SPDX-License-Identifier: Apache-2.0
"""Rebuild the crash target app (`fixtures/dummy-app/`, ADR-0046). Never runs in CI.

It needs an Android SDK (`ANDROID_HOME`) with the build-tools, platform and NDK named below and a
JDK 17 or later on `PATH`. It downloads nothing:

    uv run python scripts/build_dummy_app.py

The app is Java on framework APIs alone plus one C file, built with `aapt2`, `javac`, `d8`, the
NDK's `clang`, `zipalign` and `apksigner`. Every entry of the APK is stored uncompressed, so the
bytes depend on the tools only: with the same tools and JDK they are the same on every run.
`dist/` holds the committed APK, `build/` everything else.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

BUILD_TOOLS = "36.1.0"
PLATFORM = "android-35"
NDK = "30.0.16248370"  # r30
MIN_SDK = "26"
TARGET_SDK = "35"
MIN_JDK = 17

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "dummy-app"
SOURCES = FIXTURE / "src"
KEY = FIXTURE / "test-key.p12"
# A throwaway key that signs nothing but this app.
KEY_ALIAS = "bombarda-test"
KEY_PASSWORD = "bombarda-test"
APK_NAME = "dummy.apk"
LIBRARY = "libdummy.so"
NATIVE_FUNCTION = "Java_dev_bombarda_dummy_NativeCrash_nativeReadTarget"

# ABI: the clang target triple and the last instruction before the return, which must be the read
# of the int through the pointer into the return register. Without it the compiler dropped the
# read or replaced it with a trap.
ABIS = {
    "arm64-v8a": ("aarch64-linux-android", r"ldr\tw0, \[x\d+\]"),
    "x86_64": ("x86_64-linux-android", r"movl\t\(%r\w+\), %eax"),
}
_ZIP_TIME = (1980, 1, 1, 0, 0, 0)


@dataclass(frozen=True)
class Tools:
    aapt2: Path
    d8: Path
    zipalign: Path
    apksigner: Path
    android_jar: Path
    clang: Path
    objdump: Path


def main(argv: list[str] | None = None) -> int:
    del argv
    tools = _tools()
    work = FIXTURE / "build"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()

    linked = _link_resources(tools, work)
    dex = _compile_java(tools, work)
    libraries = {abi: _compile_native(tools, abi, work) for abi in ABIS}
    unaligned = _assemble(work / "unaligned.apk", linked, dex, libraries)
    aligned = work / "aligned.apk"
    _run(tools.zipalign, "-f", "-P", "16", "4", unaligned, aligned)

    dist = FIXTURE / "dist"
    shutil.rmtree(dist, ignore_errors=True)
    dist.mkdir()
    apk = dist / APK_NAME
    _run(tools.apksigner, "sign", "--ks", KEY, "--ks-type", "PKCS12",
         "--ks-pass", f"pass:{KEY_PASSWORD}", "--ks-key-alias", KEY_ALIAS,
         "--key-pass", f"pass:{KEY_PASSWORD}", "--min-sdk-version", MIN_SDK,
         # APK Signature Scheme v2 and v3 only: v1 would add compressed entries.
         "--v1-signing-enabled", "false", "--v4-signing-enabled", "false",
         "--out", apk, aligned)  # fmt: skip
    _run(tools.apksigner, "verify", apk)
    sums = f"{_sha256(apk)}  {apk.name}\n"
    (FIXTURE / "SHA256SUMS").write_text(sums, encoding="utf-8")
    print(f"{apk.stat().st_size} bytes")
    print(sums, end="")
    return 0


def _tools() -> Tools:
    home = os.environ.get("ANDROID_HOME")
    if not home:
        raise SystemExit("ANDROID_HOME names no Android SDK")
    sdk = Path(home)
    build_tools = sdk / "build-tools" / BUILD_TOOLS
    ndk = sdk / "ndk" / NDK
    llvm = ndk / "toolchains" / "llvm" / "prebuilt" / "linux-x86_64" / "bin"
    if not ndk.is_dir():
        raise SystemExit(
            f'missing: NDK {NDK} in {ndk}; install it with: android sdk install "ndk;{NDK}"'
        )
    tools = Tools(
        aapt2=build_tools / "aapt2",
        d8=build_tools / "d8",
        zipalign=build_tools / "zipalign",
        apksigner=build_tools / "apksigner",
        android_jar=sdk / "platforms" / PLATFORM / "android.jar",
        clang=llvm / "clang",
        objdump=llvm / "llvm-objdump",
    )
    for needed in (tools.aapt2, tools.d8, tools.zipalign, tools.apksigner, tools.android_jar,
                   tools.clang, tools.objdump):  # fmt: skip
        if not needed.is_file():
            raise SystemExit(f"missing: {needed}")
    version = subprocess.run(["javac", "-version"], capture_output=True, text=True, check=True)
    found = re.search(r"javac (\d+)", version.stdout + version.stderr)
    if found is None or int(found.group(1)) < MIN_JDK:
        raise SystemExit(f"needs a JDK {MIN_JDK} or later on PATH, found: {version.stdout}")
    return tools


def _link_resources(tools: Tools, work: Path) -> Path:
    compiled = work / "res.zip"
    _run(tools.aapt2, "compile", "--dir", SOURCES / "res", "-o", compiled)
    linked = work / "linked.apk"
    _run(tools.aapt2, "link", "-I", tools.android_jar, "--manifest",
         SOURCES / "AndroidManifest.xml", "--min-sdk-version", MIN_SDK,
         "--target-sdk-version", TARGET_SDK, "--debug-mode", "--java", work / "gen",
         "-o", linked, compiled)  # fmt: skip
    return linked


def _compile_java(tools: Tools, work: Path) -> Path:
    classes = work / "classes"
    sources = sorted([*(SOURCES / "java").rglob("*.java"), *(work / "gen").rglob("R.java")])
    _run("javac", "-nowarn", "--release", "11", "-cp", tools.android_jar, "-d", classes,
         *sources)  # fmt: skip
    # d8 keeps the debug information by default: stack traces carry file names and lines.
    _run(tools.d8, "--min-api", MIN_SDK, "--lib", tools.android_jar, "--output", work,
         *sorted(classes.rglob("*.class")))  # fmt: skip
    return work / "classes.dex"


def _compile_native(tools: Tools, abi: str, work: Path) -> Path:
    triple, load = ABIS[abi]
    out = work / "lib" / abi / LIBRARY
    out.parent.mkdir(parents=True)
    _run(tools.clang, f"--target={triple}{MIN_SDK}", "-shared", "-fPIC", "-O2", "-g0",
         "-fno-delete-null-pointer-checks", f"-ffile-prefix-map={SOURCES}=src",
         "-Wl,--build-id=none", "-Wl,-z,max-page-size=16384", "-o", out,
         SOURCES / "jni" / "nat01.c")  # fmt: skip
    _check_null_read(tools, out, load)
    return out


def _check_null_read(tools: Tools, library: Path, load: str) -> None:
    """Fail unless the native function ends with the read through the pointer."""
    listing = subprocess.run(
        [str(tools.objdump), "-d", f"--disassemble-symbols={NATIVE_FUNCTION}", str(library)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    body = listing.split(f"<{NATIVE_FUNCTION}>:", 1)
    if len(body) != 2:
        raise SystemExit(f"{library}: {NATIVE_FUNCTION} not found")
    # Each line is "address: bytes<TAB>mnemonic<TAB>operands"; the padding after `ret` is not code.
    instructions = [
        "\t".join(part.strip() for part in line.split("\t")[1:])
        for line in body[1].splitlines()
        if "\t" in line and ":" in line.split("\t")[0]
    ]
    returns = [index for index, text in enumerate(instructions) if text.startswith("ret")]
    if not returns or returns[0] == 0 or not re.fullmatch(load, instructions[returns[0] - 1]):
        raise SystemExit(f"{library}: {NATIVE_FUNCTION} does not end with the null read")


def _assemble(out: Path, linked: Path, dex: Path, libraries: dict[str, Path]) -> Path:
    """Write every entry uncompressed, with fixed times, in a fixed order."""
    with zipfile.ZipFile(linked) as source, zipfile.ZipFile(out, "w") as apk:
        for name in source.namelist():
            _add(apk, name, source.read(name))
        _add(apk, "classes.dex", dex.read_bytes())
        for abi, library in sorted(libraries.items()):
            _add(apk, f"lib/{abi}/{LIBRARY}", library.read_bytes())
    return out


def _add(archive: zipfile.ZipFile, name: str, data: bytes) -> None:
    archive.writestr(zipfile.ZipInfo(name, _ZIP_TIME), data, compress_type=zipfile.ZIP_STORED)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run(*command: object) -> None:
    subprocess.run([str(part) for part in command], check=True)


if __name__ == "__main__":
    sys.exit(main())
