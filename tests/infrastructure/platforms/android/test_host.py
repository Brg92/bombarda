# SPDX-License-Identifier: Apache-2.0
"""The parsers of what the emulator and the host say."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.infrastructure.platforms.android.host import (
    is_bombarda_command,
    parse_avd_list,
    parse_listeners,
    socket_inodes,
)

_names = st.text("abcXYZ019._-", min_size=1, max_size=20)
# Log lines hold spaces, as `INFO    | Storing crashdata in: /tmp/x` does.
_noise = st.sampled_from(
    ["", "   ", "INFO    | Storing crashdata in: /tmp/x", "WARNING | no snapshot", "Error:"]
)


@given(st.lists(_names, unique=True), st.lists(_noise), st.sampled_from(["\n", "\r\n"]))
def test_reads_the_names_whatever_noise_surrounds_them(
    names: list[str], noise: list[str], newline: str
) -> None:
    lines = [*noise, *(f"{name}" for name in names), *noise]

    assert parse_avd_list(newline.join(lines)) == tuple(names)


@given(st.text())
def test_any_output_gives_names_without_spaces(output: str) -> None:
    assert all(name and not any(map(str.isspace, name)) for name in parse_avd_list(output))


def test_reads_the_listeners_that_loopback_reaches() -> None:
    table = (
        "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt uid ...\n"
        "   0: 0100007F:15B2 00000000:0000 0A 00000000:00000000 00:00000000 00000000 1000 0 11 1\n"
        "   1: 00000000:15B3 00000000:0000 0A 00000000:00000000 00:00000000 00000000 1000 0 22 1\n"
        # An established connection and a listener on another address are not listeners here.
        "   2: 0100007F:15B4 0100007F:9C40 01 00000000:00000000 00:00000000 00000000 1000 0 33 1\n"
        "   3: 0500A8C0:15B5 00000000:0000 0A 00000000:00000000 00:00000000 00000000 1000 0 44 1\n"
    )

    assert parse_listeners(table) == {5554: frozenset({11}), 5555: frozenset({22})}


def test_reads_the_sockets_among_open_files() -> None:
    targets = ["/dev/null", "socket:[123]", "pipe:[4]", "socket:[56]", "anon_inode:[eventfd]"]

    assert socket_inodes(targets) == {123, 56}


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        pytest.param(["/home/u/.local/bin/bombarda", "run"], True, id="console-script"),
        pytest.param(["bombarda"], True, id="console-script-alone"),
        pytest.param(["/usr/bin/python3", "-m", "bombarda"], True, id="python-m-package"),
        pytest.param(["python3.11", "-m", "bombarda.cli", "list"], True, id="python-m-cli"),
        pytest.param(["python3", "-I", "/venv/bin/bombarda", "run"], True, id="python-script"),
        pytest.param(["python3", "-m", "pytest"], False, id="other-module"),
        pytest.param(["python3", "/venv/bin/other"], False, id="other-script"),
        pytest.param(["/usr/bin/adb", "server"], False, id="other-program"),
        pytest.param(["python3", "-c"], False, id="no-script"),
        pytest.param([], False, id="empty"),
    ],
)
def test_recognises_a_bombarda_command_line(arguments: list[str], expected: bool) -> None:
    assert is_bombarda_command(arguments) is expected
