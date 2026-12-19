# SPDX-License-Identifier: Apache-2.0
"""The parsers of what the emulator and the host say."""

import sys

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.infrastructure.platforms.android.host import (
    is_bombarda_command,
    parse_avd_list,
    parse_listeners,
    socket_inodes,
)
from tests.fakes import proc_net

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
    table = proc_net.table(
        proc_net.row("127.0.0.1", 5554, 11),
        proc_net.row("0.0.0.0", 5555, 22),
        # An established connection and a listener on another address are not listeners here.
        proc_net.row("127.0.0.1", 5556, 33, proc_net.ESTABLISHED),
        proc_net.row("192.168.0.5", 5557, 44),
    )

    assert parse_listeners(table, proc_net.table()) == {
        5554: frozenset({11}),
        5555: frozenset({22}),
    }


def test_every_address_of_127_0_0_0_8_is_loopback() -> None:
    table = proc_net.table(
        proc_net.row("127.0.0.2", 5554, 1),
        proc_net.row("127.255.255.254", 5556, 2),
        proc_net.row("128.0.0.1", 5558, 3),
        proc_net.row("126.255.255.255", 5560, 4),
    )

    assert parse_listeners(table) == {5554: frozenset({1}), 5556: frozenset({2})}


def test_reads_the_ipv6_table() -> None:
    tcp6 = proc_net.table(
        proc_net.row("::1", 5554, 1),
        proc_net.row("::", 5556, 2),
        proc_net.row("::ffff:127.0.0.1", 5558, 3),
        proc_net.row("::ffff:127.0.0.9", 5560, 4),
        proc_net.row("::ffff:0.0.0.0", 5562, 5),
        proc_net.row("::ffff:10.0.0.1", 5564, 6),
        proc_net.row("fe80::1", 5566, 7),
        proc_net.row("2001:db8::1", 5568, 8),
        proc_net.row("::1", 5570, 9, proc_net.ESTABLISHED),
    )

    assert parse_listeners(proc_net.table(), tcp6) == {
        5554: frozenset({1}),
        5556: frozenset({2}),
        5558: frozenset({3}),
        5560: frozenset({4}),
        5562: frozenset({5}),
    }


def test_both_tables_add_up_and_a_port_can_have_several_owners() -> None:
    tcp = proc_net.table(proc_net.row("127.0.0.1", 5554, 1))
    tcp6 = proc_net.table(proc_net.row("::1", 5554, 2))

    assert parse_listeners(tcp, tcp6) == {5554: frozenset({1, 2})}


@pytest.mark.parametrize(
    "row",
    [
        "",
        "garbage",
        "   0: 0100007F:15B2 00000000:0000 0A 0:0 00:0 0 1000 0",  # no inode
        "   0: 0100007F:ZZZZ 00000000:0000 0A 0:0 00:0 0 1000 0 11 1",  # port
        "   0: 0100007:15B2 00000000:0000 0A 0:0 00:0 0 1000 0 11 1",  # short address
        "   0: GGGGGGGG:15B2 00000000:0000 0A 0:0 00:0 0 1000 0 11 1",  # not hex
        "   0: 0100007F15B2 00000000:0000 0A 0:0 00:0 0 1000 0 11 1",  # no port
        "   0: 0100007F:15B2 00000000:0000 0A 0:0 00:0 0 1000 0 inode 1",  # inode
    ],
)
def test_a_row_that_cannot_be_read_is_skipped(row: str) -> None:
    good = proc_net.row("127.0.0.1", 5556, 7)

    assert parse_listeners(proc_net.table(row, good)) == {5556: frozenset({7})}


def test_the_addresses_follow_the_byte_order_of_the_host(monkeypatch: pytest.MonkeyPatch) -> None:
    # 127.0.0.1 is 0100007F on a little-endian host and 7F000001 on a big-endian one.
    monkeypatch.setattr(sys, "byteorder", "big")
    row = "   0: 7F000001:15B2 00000000:0000 0A 0:0 00:0 0 1000 0 11 1"

    assert parse_listeners(row) == {5554: frozenset({11})}

    monkeypatch.setattr(sys, "byteorder", "little")

    assert parse_listeners(row) == {}


@given(st.text())
def test_any_text_gives_a_table_without_an_error(text: str) -> None:
    assert isinstance(parse_listeners(text, text), dict)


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
        pytest.param(["python3", "-W", "ignore", "-m", "bombarda"], True, id="W-separate"),
        pytest.param(["python3", "-Wignore", "-m", "bombarda"], True, id="W-attached"),
        pytest.param(["python3", "-X", "dev", "-m", "bombarda", "run"], True, id="X-separate"),
        pytest.param(["python3", "-Xdev", "-m", "bombarda"], True, id="X-attached"),
        pytest.param(["python3", "-X", "utf8", "-W", "error", "-m", "bombarda"], True, id="W-X"),
        pytest.param(["python3", "-Bm", "bombarda"], True, id="flags-then-m"),
        pytest.param(["python3", "-IW", "ignore", "-m", "bombarda"], True, id="flags-then-W"),
        pytest.param(["python3", "-IXdev", "-m", "bombarda"], True, id="flags-then-X-attached"),
        pytest.param(["python3", "-mbombarda"], True, id="m-attached"),
        pytest.param(["python3", "-Bmbombarda.cli", "list"], True, id="flags-m-attached-cli"),
        pytest.param(["python3", "-m", "bombarda.cli"], True, id="m-cli"),
        pytest.param(
            ["python3", "--check-hash-based-pycs", "never", "-m", "bombarda"],
            True,
            id="long-option-with-argument",
        ),
        pytest.param(["python3", "-O", "-OO", "-u", "-m", "bombarda"], True, id="plain-flags"),
        pytest.param(["python3", "-W", "ignore", "/venv/bin/bombarda"], True, id="W-then-script"),
        pytest.param(["python3", "--", "/venv/bin/bombarda", "run"], True, id="double-dash"),
        pytest.param(["python3", "-I", "--", "bombarda"], True, id="flag-then-double-dash"),
        pytest.param(["python3", "-m", "bombardament"], False, id="similar-module"),
        pytest.param(["python3", "-mbombardament"], False, id="similar-module-attached"),
        pytest.param(["python3", "-W", "bombarda", "script.py"], False, id="W-argument-is-not-m"),
        pytest.param(["python3", "-X", "bombarda", "script.py"], False, id="X-argument-named"),
        pytest.param(["python3", "-Wbombarda", "other.py"], False, id="W-attached-argument-named"),
        pytest.param(["python3", "-c", "import bombarda"], False, id="c-command"),
        pytest.param(["python3", "-cimport", "bombarda"], False, id="c-attached"),
        pytest.param(["python3", "-Bc", "bombarda"], False, id="flags-then-c"),
        pytest.param(["python3", "-", "bombarda"], False, id="standard-input"),
        pytest.param(["python3", "-W", "ignore"], False, id="W-without-script"),
        pytest.param(["python3", "-m"], False, id="m-without-module"),
        pytest.param(["python3", "--", "script.py", "-m", "bombarda"], False, id="after-script"),
        pytest.param(["python3", "script.py", "-m", "bombarda"], False, id="script-argument"),
        pytest.param(["python3", "--version"], False, id="long-option-alone"),
        pytest.param(["python3", "--", "-m"], False, id="m-after-double-dash"),
        pytest.param([], False, id="empty"),
    ],
)
def test_recognises_a_bombarda_command_line(arguments: list[str], expected: bool) -> None:
    assert is_bombarda_command(arguments) is expected


@given(st.lists(st.text(max_size=12), max_size=6))
def test_a_command_line_without_bombarda_in_it_is_never_bombarda(words: list[str]) -> None:
    arguments = ["/usr/bin/python3", *(word.replace("bombarda", "x") for word in words)]

    assert not is_bombarda_command(arguments)
