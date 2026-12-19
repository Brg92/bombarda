# SPDX-License-Identifier: Apache-2.0
"""The `aapt2` transport against scripts written for the test: no Android tool needed."""

import asyncio
import time
from pathlib import Path

import pytest

from bombarda.domain.errors import PortError
from bombarda.infrastructure.platforms.android.transport import aapt2, process
from bombarda.infrastructure.platforms.android.transport.aapt2 import Aapt2Transport
from bombarda.infrastructure.platforms.android.transport.process import run_blocking


def _script(path: Path, body: str) -> str:
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)
    return str(path)


def _appears(path: Path) -> None:
    deadline = time.monotonic() + 10
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(0.01)


def test_returns_what_aapt2_prints_for_the_manifest_and_the_resources(tmp_path: Path) -> None:
    tool = _script(tmp_path / "aapt2", 'echo "$2 $3"')
    transport = Aapt2Transport()

    assert transport.dump_manifest(tool, tmp_path / "a.apk").startswith("xmltree ")
    assert transport.dump_resources(tool, tmp_path / "a.apk").startswith("resources ")


def test_a_failure_says_why_and_names_the_file(tmp_path: Path) -> None:
    tool = _script(tmp_path / "aapt2", "echo 'not a zip' >&2; exit 1")

    with pytest.raises(PortError, match=r"could not read a\.apk: not a zip"):
        Aapt2Transport().dump_manifest(tool, tmp_path / "a.apk")


def test_a_program_that_cannot_be_started_is_a_port_error(tmp_path: Path) -> None:
    with pytest.raises(PortError, match="aapt2 could not be run"):
        Aapt2Transport().dump_manifest(str(tmp_path / "missing"), tmp_path / "a.apk")


def test_a_run_that_takes_too_long_is_a_port_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(aapt2, "_TIMEOUT_SECONDS", 0.3)
    tool = _script(tmp_path / "aapt2", "sleep 30")

    with pytest.raises(PortError, match=r"aapt2 could not be run: .*timed out after 0\.3 seconds"):
        Aapt2Transport().dump_manifest(tool, tmp_path / "a.apk")


@pytest.mark.asyncio
async def test_a_cancelled_read_ends_aapt2_and_does_not_run_it_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(process, "GRACE_SECONDS", 0.2)
    started = tmp_path / "started"
    tool = _script(tmp_path / "aapt2", f'echo "$$" >> "{started}"; sleep 60')
    apk = tmp_path / "a.apk"
    transport = Aapt2Transport()

    def read() -> None:
        transport.dump_manifest(tool, apk)
        transport.dump_resources(tool, apk)

    task = asyncio.ensure_future(run_blocking(read))
    await asyncio.to_thread(_appears, started)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert len(started.read_text().split()) == 1  # the second dump never started
