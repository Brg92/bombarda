# SPDX-License-Identifier: Apache-2.0
"""The transport against scripts written for the test: no Android tool needed."""

import os
from pathlib import Path

import pytest

from bombarda.domain.errors import PortError
from bombarda.infrastructure.platforms.android.transport.tools import ToolRun, ToolTransport


def _script(path: Path, body: str) -> str:
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)
    return str(path)


def test_returns_both_outputs_and_the_exit_code(tmp_path: Path) -> None:
    tool = _script(tmp_path / "tool", 'echo "$1 $NAME"; echo wrong >&2; exit 3')

    run = ToolTransport().run([tool, "hello"], {"NAME": "there"}, 10)

    assert run == ToolRun(3, "hello there\n", "wrong\n")


def test_gives_no_input_to_the_program(tmp_path: Path) -> None:
    tool = _script(tmp_path / "tool", "read line || echo nothing")

    assert ToolTransport().run([tool], {}, 10).stdout == "nothing\n"


def test_stops_waiting_even_when_a_child_of_the_program_stays(tmp_path: Path) -> None:
    pid = tmp_path / "pid"
    tool = _script(tmp_path / "tool", f'echo early; sleep 30 & echo $! > "{pid}"; wait')

    try:
        run = ToolTransport().run([tool], dict(os.environ), 0.5)
    finally:
        if pid.exists():
            os.kill(int(pid.read_text()), 9)

    assert (run.code, run.stdout) == (None, "early\n")


def test_a_program_that_cannot_be_started_is_a_port_error(tmp_path: Path) -> None:
    with pytest.raises(PortError, match="could not be run"):
        ToolTransport().run([str(tmp_path / "missing")], {}, 10)


def test_finds_files_and_programs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tool = _script(tmp_path / "tool", "true")
    data = tmp_path / "data"
    data.write_text("x", encoding="utf-8")
    monkeypatch.setenv("PATH", str(tmp_path))
    transport = ToolTransport()

    assert transport.which("tool") == tool
    assert transport.which("data") is None
    assert transport.is_executable(tool)
    assert not transport.is_executable(str(data))
    assert not transport.is_executable(str(tmp_path))
    assert transport.is_file(str(data))
    assert sorted(transport.list_directory(str(tmp_path))) == ["data", "tool"]
    assert transport.list_directory(str(tmp_path / "missing")) == []
