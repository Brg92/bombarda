# SPDX-License-Identifier: Apache-2.0
from pathlib import Path

from bombarda.infrastructure.platforms.android.sdk import find_aapt2


def build_tools(sdk: Path, version: str) -> str:
    binary = sdk / "build-tools" / version / "aapt2"
    binary.parent.mkdir(parents=True)
    binary.write_text("")
    binary.chmod(0o755)
    return str(binary)


def on_path(_name: str) -> str | None:
    return "/usr/bin/aapt2"


def test_takes_the_newest_build_tools(tmp_path: Path) -> None:
    for version in ("9.0.0", "35.0.0", "36.1.0-rc1"):
        build_tools(tmp_path, version)
    newest = build_tools(tmp_path, "36.1.0")
    (tmp_path / "build-tools" / "debian").mkdir()

    assert find_aapt2({"ANDROID_HOME": str(tmp_path)}, on_path) == newest


def test_prefers_android_home_to_android_sdk_root(tmp_path: Path) -> None:
    home = build_tools(tmp_path / "home", "34.0.0")
    build_tools(tmp_path / "root", "36.0.0")
    environment = {
        "ANDROID_HOME": str(tmp_path / "home"),
        "ANDROID_SDK_ROOT": str(tmp_path / "root"),
    }

    assert find_aapt2(environment, on_path) == home


def test_falls_back_to_android_sdk_root(tmp_path: Path) -> None:
    root = build_tools(tmp_path, "36.0.0")
    environment = {"ANDROID_HOME": str(tmp_path / "nowhere"), "ANDROID_SDK_ROOT": str(tmp_path)}

    assert find_aapt2(environment, on_path) == root


def test_falls_back_to_the_path_when_no_build_tools_has_it(tmp_path: Path) -> None:
    (tmp_path / "build-tools" / "36.0.0").mkdir(parents=True)

    assert find_aapt2({"ANDROID_HOME": str(tmp_path)}, on_path) == "/usr/bin/aapt2"
    assert find_aapt2({}, on_path) == "/usr/bin/aapt2"
    assert find_aapt2({}, lambda _name: None) is None


def test_reads_the_environment_of_the_process_by_default() -> None:
    found = find_aapt2()

    assert found is None or Path(found).name == "aapt2"
