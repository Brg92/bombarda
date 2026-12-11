# SPDX-License-Identifier: Apache-2.0
"""The one lookup of `aapt2`, which `doctor` and the install share (ADR-0042)."""

from pathlib import Path

import pytest

from bombarda.infrastructure.platforms.android.apk import ApkReader
from bombarda.infrastructure.platforms.android.diagnostics import AndroidDiagnostics
from bombarda.infrastructure.platforms.android.sdk import find_aapt2
from bombarda.infrastructure.platforms.android.transport.tools import ToolTransport
from tests.fakes.adb_transport import FakeAdbTransport
from tests.fakes.apk import FakeManifestDumper, manifest_dump, write_apk
from tests.fakes.host_tools import FakeMachine, FakeTools

_HOME = {"ANDROID_HOME": "/home-sdk"}
_ROOT = {"ANDROID_SDK_ROOT": "/root-sdk"}
_BOTH = _HOME | _ROOT
_ON_PATH = "/usr/bin/aapt2"


def _in(sdk: str, version: str) -> str:
    return f"/{sdk}/build-tools/{version}/aapt2"


@pytest.mark.parametrize(
    ("environment", "executable", "expected"),
    [
        (_HOME, {_in("home-sdk", "36.0.0")}, _in("home-sdk", "36.0.0")),
        (_ROOT, {_in("root-sdk", "36.0.0")}, _in("root-sdk", "36.0.0")),
        (
            _BOTH,
            {_in("home-sdk", "34.0.0"), _in("root-sdk", "36.0.0")},
            _in("home-sdk", "34.0.0"),
        ),
        (_BOTH, {_in("root-sdk", "36.0.0")}, _in("root-sdk", "36.0.0")),
        (_HOME, {_in("home-sdk", v) for v in ("9.0.0", "36.1.0")}, _in("home-sdk", "36.1.0")),
        (
            _HOME,
            {_in("home-sdk", v) for v in ("36.1.0-rc1", "36.1.0")},
            _in("home-sdk", "36.1.0"),
        ),
        # A preview of a later version wins over the stable one.
        (
            _HOME,
            {_in("home-sdk", v) for v in ("36.1.0", "37.0.0-rc1")},
            _in("home-sdk", "37.0.0-rc1"),
        ),
        (
            _HOME,
            {_in("home-sdk", v) for v in ("37.0.0-alpha2", "37.0.0-beta1")},
            _in("home-sdk", "37.0.0-beta1"),
        ),
        (_HOME, {_in("home-sdk", v) for v in ("debian", "36.0.0-preview")}, _ON_PATH),
        (_HOME, set[str](), _ON_PATH),
        ({}, {_in("home-sdk", "36.0.0")}, _ON_PATH),
    ],
    ids=[
        "only ANDROID_HOME",
        "only ANDROID_SDK_ROOT",
        "ANDROID_HOME first",
        "ANDROID_HOME without it",
        "versions as numbers",
        "release over its preview",
        "later preview over stable",
        "beta over alpha",
        "not version folders",
        "none that can be executed",
        "no SDK variable",
    ],
)
def test_looks_in_the_sdk_and_then_on_the_path(
    environment: dict[str, str], executable: set[str], expected: str
) -> None:
    files = FakeTools(files=executable, on_path={"aapt2": _ON_PATH})

    assert find_aapt2(environment, files) == expected


def test_finds_nothing_without_a_binary() -> None:
    assert find_aapt2(_BOTH, FakeTools(files=set(), on_path={})) is None


def _binary(sdk: Path, version: str, mode: int = 0o755) -> str:
    binary = sdk / "build-tools" / version / "aapt2"
    binary.parent.mkdir(parents=True)
    binary.write_text("#!/bin/sh\necho 'Android Asset Packaging Tool (aapt) 2.20-1' >&2\n")
    binary.chmod(mode)
    return str(binary)


def test_reads_the_host_and_skips_a_file_that_cannot_be_executed(tmp_path: Path) -> None:
    usable = _binary(tmp_path, "35.0.0")
    _binary(tmp_path, "36.0.0", mode=0o644)

    assert find_aapt2({"ANDROID_HOME": str(tmp_path)}) == usable


@pytest.mark.asyncio
async def test_doctor_and_the_install_take_the_same_binary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # `ANDROID_HOME` has none, and the newest of the other SDK is a preview.
    (tmp_path / "home" / "build-tools" / "36.0.0").mkdir(parents=True)
    _binary(tmp_path / "root", "36.1.0")
    preview = _binary(tmp_path / "root", "37.0.0-rc1")
    environment = {
        "ANDROID_HOME": str(tmp_path / "home"),
        "ANDROID_SDK_ROOT": str(tmp_path / "root"),
    }
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    dumper = FakeManifestDumper()
    diagnostics = AndroidDiagnostics(ToolTransport(), FakeMachine(), FakeAdbTransport, environment)

    checked = await diagnostics.aapt2()
    ApkReader(dumper).read(write_apk(tmp_path / "app.apk", manifest_dump()))

    assert checked.path == preview
    assert dumper.ran_with == [preview]
