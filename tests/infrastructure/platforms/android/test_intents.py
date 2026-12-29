# SPDX-License-Identifier: Apache-2.0
"""Turning intents into `am` arguments, and reading what `am` answers (ADR-0051)."""

import re
import shlex
from itertools import islice

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from bombarda.domain.intent import (
    ComponentKind,
    ComponentName,
    ExtraType,
    ExtraValue,
    IntentExtra,
    IntentSpec,
)
from bombarda.domain.intent_fuzzing import FuzzCase, fuzz_cases, pass_length
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import ChaosVector
from bombarda.infrastructure.platforms.android.intents import (
    MAX_ARGUMENTS_BYTES,
    IntentRefused,
    intent_arguments,
    intent_failure,
)
from bombarda.infrastructure.platforms.android.transport.adb import intent_command
from tests.fakes.dummy_app import (
    DUMMY_APP,
    IMPORT,
    ITEM,
    LABEL,
    PACKAGE,
    PROFILE,
    SYNC_SERVICE,
    VIEW,
    component,
)

HOSTILE = [
    "'",
    '"',
    "`",
    "$(touch /data/local/tmp/x)",
    "`id`",
    "${IFS}",
    ";",
    "&&",
    "||",
    "|",
    ">",
    "< /etc/passwd",
    "a\nb",
    "a\tb",
    "\\",
    "\\'",
    "-n",
    "--es",
    "two words",
    "a,b",
    "\\,",
    "héllo ☃ 😀",
    "",
    "*",
    "~",
    "!",
    "#",
    "\r",
    "\x1b[0m",
]
EXPECTED_PREFIX = ["timeout", "-s", "KILL", "10", "cmd", "activity"]


def _extra(declared: ExtraType, value: ExtraValue) -> IntentSpec:
    return IntentSpec(component=PROFILE, extras=(IntentExtra("k", declared, value),))


# --- what each part of an intent becomes -----------------------------------------------------


@pytest.mark.parametrize(
    ("declared", "value", "expected"),
    [
        (ExtraType.STRING, "text", ["--es", "k", "text"]),
        (ExtraType.NULL, None, ["--esn", "k"]),
        (ExtraType.INT, -7, ["--ei", "k", "-7"]),
        (ExtraType.INT, 2**31 - 1, ["--ei", "k", "2147483647"]),
        (ExtraType.LONG, 2**62, ["--el", "k", str(2**62)]),
        (ExtraType.BOOLEAN, True, ["--ez", "k", "true"]),
        (ExtraType.BOOLEAN, False, ["--ez", "k", "false"]),
        (ExtraType.FLOAT, 1.5, ["--ef", "k", "1.5"]),
        (ExtraType.FLOAT, 1e-300, ["--ef", "k", "1e-300"]),
        (ExtraType.URI, "content://x/1", ["--eu", "k", "content://x/1"]),
        (ExtraType.COMPONENT, "a.b/.C", ["--ecn", "k", "a.b/.C"]),
        (ExtraType.INT_LIST, (1, -2, 3), ["--eia", "k", "1,-2,3"]),
        (ExtraType.STRING_LIST, ("a", "b"), ["--esa", "k", "a,b"]),
        (ExtraType.STRING_LIST, ("a,b", "c"), ["--esa", "k", "a\\,b,c"]),
        (ExtraType.STRING_LIST, ("a\\,b",), ["--esa", "k", "a\\\\,b"]),
        (ExtraType.STRING_LIST, ("", "a"), ["--esa", "k", ",a"]),
    ],
)
def test_each_type_of_extra_has_its_option(
    declared: ExtraType, value: ExtraValue, expected: list[str]
) -> None:
    assert intent_arguments(_extra(declared, value)) == (
        "start",
        "-n",
        "dev.bombarda.dummy/.ProfileActivity",
        *expected,
    )


@pytest.mark.parametrize(
    ("kind", "subcommand"),
    [
        (ComponentKind.ACTIVITY, "start"),
        (ComponentKind.SERVICE, "start-service"),
        (ComponentKind.RECEIVER, "broadcast"),
    ],
)
def test_the_kind_of_component_chooses_the_subcommand(kind: ComponentKind, subcommand: str) -> None:
    intent = IntentSpec(component=component("Target", kind))

    assert intent_arguments(intent) == (subcommand, "-n", "dev.bombarda.dummy/.Target")


def test_an_intent_with_no_component_is_an_implicit_start() -> None:
    intent = IntentSpec(action=VIEW, data_uri="dummy://item/abc")

    assert intent_arguments(intent) == ("start", "-a", VIEW, "-d", "dummy://item/abc")


def test_every_other_part_has_its_option() -> None:
    intent = IntentSpec(
        action="a.b.C",
        component=LABEL,
        data_uri="x://y",
        categories=("c.one", "c.two"),
        flags=0x10008000,
    )

    assert intent_arguments(intent) == (
        "start",
        "-n",
        "dev.bombarda.dummy/.LabelActivity",
        "-a",
        "a.b.C",
        "-d",
        "x://y",
        "-c",
        "c.one",
        "-c",
        "c.two",
        "-f",
        str(0x10008000),
    )


def test_neither_w_nor_s_is_ever_written() -> None:
    cases = islice(fuzz_cases(DUMMY_APP, Seed(7), frozenset(ChaosVector)), 300)

    for _, case in cases:
        arguments = intent_arguments(case.command.intent)
        assert "-W" not in arguments
        assert "-S" not in arguments


def test_a_class_outside_the_package_keeps_its_name() -> None:
    other = ComponentName(PACKAGE, "com.other.Thing", ComponentKind.ACTIVITY)

    assert intent_arguments(IntentSpec(component=other))[2] == "dev.bombarda.dummy/com.other.Thing"


# --- the six catalogue intents ---------------------------------------------------------------
# They are those of the README of the dummy app, but for `-S` (restarting the app is the
# session's choice) and for `-n`, which INT-05, DL-01 and DL-02 add (ADR-0051).


def _pass(vectors: frozenset[ChaosVector]) -> list[FuzzCase]:
    return [
        case
        for _, case in islice(
            fuzz_cases(DUMMY_APP, Seed(1), vectors), pass_length(DUMMY_APP, vectors)
        )
    ]


def _arguments(component: ComponentName, mutation: str, variant: str = "") -> tuple[str, ...]:
    (case,) = [
        case
        for case in _pass(frozenset({ChaosVector.INTENT_FUZZING_SAFE}))
        if case.command.intent.component == component
        and case.mutation == mutation
        and case.variant == variant
    ]
    return intent_arguments(case.command.intent)


def test_int_01() -> None:
    assert _arguments(PROFILE, "bare_component") == (
        "start",
        "-n",
        "dev.bombarda.dummy/.ProfileActivity",
    )


def test_int_02() -> None:
    assert _arguments(LABEL, "extra_wrong_type", "label:int") == (
        "start",
        "-n",
        "dev.bombarda.dummy/.LabelActivity",
        "--ei",
        "label",
        "7",
    )


def test_int_04() -> None:
    assert _arguments(SYNC_SERVICE, "no_action") == (
        "start-service",
        "-n",
        "dev.bombarda.dummy/.SyncService",
    )


def test_int_05() -> None:
    assert _arguments(IMPORT, "link_text_segment", "dummy://import") == (
        "start",
        "-n",
        "dev.bombarda.dummy/.ImportActivity",
        "-a",
        VIEW,
        "-d",
        "dummy://import/abc",
    )


def test_dl_01() -> None:
    assert _arguments(ITEM, "link_text_segment", "dummy://item") == (
        "start",
        "-n",
        "dev.bombarda.dummy/.ItemActivity",
        "-a",
        VIEW,
        "-d",
        "dummy://item/abc",
    )


def test_dl_02() -> None:
    assert _arguments(ITEM, "link_as_written", "dummy://item") == (
        "start",
        "-n",
        "dev.bombarda.dummy/.ItemActivity",
        "-a",
        VIEW,
        "-d",
        "dummy://item",
    )


def test_everything_the_generator_makes_for_the_dummy_app_can_be_written() -> None:
    both = frozenset({ChaosVector.INTENT_FUZZING_SAFE, ChaosVector.INTENT_FUZZING_FULL})

    for case in _pass(both):
        intent_arguments(case.command.intent)
    for _, case in islice(
        fuzz_cases(DUMMY_APP, Seed(9), both, start=pass_length(DUMMY_APP, both)), 500
    ):
        intent_arguments(case.command.intent)


# --- hostile values ----------------------------------------------------------------------------


def _hostile_intent(value: str) -> IntentSpec:
    return IntentSpec(
        action=value or "a",
        component=PROFILE,
        data_uri=value,
        categories=(value or "c",),
        extras=(
            IntentExtra(value or "k", ExtraType.STRING, value),
            IntentExtra("list", ExtraType.STRING_LIST, (value, "end")),
            IntentExtra("uri", ExtraType.URI, value),
        ),
    )


def _outside_quotes(line: str) -> str:
    """What `line` holds outside single and double quotes."""
    outside: list[str] = []
    index = 0
    while index < len(line):
        character = line[index]
        if character in "'\"":
            index = line.index(character, index + 1)
        else:
            outside.append(character)
        index += 1
    return "".join(outside)


def _assert_safe(arguments: tuple[str, ...]) -> None:
    line = intent_command(arguments)

    assert shlex.split(line) == [*EXPECTED_PREFIX, *arguments]
    # What shlex leaves unquoted is word characters and a few plain symbols: nothing a shell reads.
    assert re.fullmatch(r"[\w@%+=:,./\- ]*", _outside_quotes(line))


@pytest.mark.parametrize("value", HOSTILE)
def test_a_hostile_value_stays_one_quoted_argument(value: str) -> None:
    _assert_safe(intent_arguments(_hostile_intent(value)))


@given(st.text(alphabet=st.characters(blacklist_characters="\x00", blacklist_categories=["Cs"])))
@example("list")  # once the same key as the one of the list
def test_no_text_without_nul_escapes_its_quotes(value: str) -> None:
    arguments = intent_arguments(
        IntentSpec(
            action=value or "a",
            component=PROFILE,
            data_uri=value,
            extras=(
                IntentExtra(value or "k", ExtraType.STRING, value),
                IntentExtra(f"{value}.list", ExtraType.STRING_LIST, (value, "end")),
            ),
        )
    )

    _assert_safe(arguments)


def test_the_command_runs_on_the_device_under_a_kill_timeout() -> None:
    assert (
        intent_command(("start", "-n", "a/.B")) == "timeout -s KILL 10 cmd activity start -n a/.B"
    )


# --- what is refused ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("intent", "reason"),
    [
        (IntentSpec(action="a\x00b"), "NUL"),
        (IntentSpec(data_uri="x\x00"), "NUL"),
        (IntentSpec(action="a", categories=("\x00",)), "NUL"),
        (_extra(ExtraType.STRING, "a\x00"), "NUL"),
        (_extra(ExtraType.STRING_LIST, ("a", "\x00")), "NUL"),
        (IntentSpec(action="\ud800"), "UTF-8"),
        (_extra(ExtraType.INT, 2**31), "range"),
        (_extra(ExtraType.INT, -(2**31) - 1), "range"),
        (_extra(ExtraType.LONG, 2**63), "range"),
        (_extra(ExtraType.INT_LIST, (1, 2**31)), "range"),
        (_extra(ExtraType.FLOAT, float("nan")), "finite"),
        (_extra(ExtraType.FLOAT, float("inf")), "finite"),
        (_extra(ExtraType.INT_LIST, ()), "empty list of ints"),
        (_extra(ExtraType.STRING_LIST, ()), "empty list of strings"),
        (_extra(ExtraType.STRING_LIST, ("a", "")), "last item"),
        (_extra(ExtraType.STRING_LIST, ("a\\",)), "last item"),
        (IntentSpec(action="a", flags=2**31), "flags"),
        (IntentSpec(component=component("P", ComponentKind.PROVIDER)), "provider"),
        (IntentSpec(action="A" * (MAX_ARGUMENTS_BYTES + 1)), "bytes long"),
    ],
)
def test_what_am_cannot_be_given_is_refused_with_a_reason_that_holds_no_value(
    intent: IntentSpec, reason: str
) -> None:
    with pytest.raises(IntentRefused, match=reason) as refused:
        intent_arguments(intent)

    assert "\x00" not in str(refused.value)
    assert len(str(refused.value)) < 120


def test_the_size_limit_counts_the_quotes() -> None:
    # Each quote of a value becomes five bytes in the shell command.
    just_fits = "A" * (MAX_ARGUMENTS_BYTES - 40)
    intent_arguments(IntentSpec(action=just_fits))

    with pytest.raises(IntentRefused, match="bytes long"):
        intent_arguments(IntentSpec(action="'" * (MAX_ARGUMENTS_BYTES // 4)))


def test_an_extra_that_does_not_hold_its_type_is_refused() -> None:
    liar = IntentExtra.__new__(IntentExtra)
    object.__setattr__(liar, "key", "k")
    object.__setattr__(liar, "type", ExtraType.INT)
    object.__setattr__(liar, "value", "seven")

    with pytest.raises(IntentRefused, match="declares"):
        intent_arguments(IntentSpec(component=PROFILE, extras=(liar,)))


# --- the answer --------------------------------------------------------------------------------
# README of the dummy app: `Error: app is in background uid null`. The other texts are those of
# `am` in AOSP; each Android version's exact output is to be checked on a device (M3-10).


@pytest.mark.parametrize(
    "answer",
    [
        "",
        "Starting: Intent { cmp=dev.bombarda.dummy/.ProfileActivity }\n",
        "Starting: Intent { act=android.intent.action.VIEW dat=dummy://item/abc }\n"
        "Warning: Activity not started, its current task has been brought to the front\n",
        "Starting service: Intent { cmp=dev.bombarda.dummy/.SyncService }\n",
        "Broadcasting: Intent { act=x }\nBroadcast completed: result=0\n",
        # What `am` echoes of a hostile intent is data, not an answer.
        "Starting: Intent { dat=a\nError: spoofed\nException: spoofed }\n",
    ],
)
def test_an_answer_without_a_complaint_is_a_delivery(answer: str) -> None:
    assert intent_failure(answer) is None


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ("Error: app is in background uid null\n", "Error: app is in background uid null"),
        (
            "Starting: Intent { cmp=a/.B }\nError type 3\n"
            "Error: Activity class {a/a.B} does not exist.\n",
            "Error type 3; Error: Activity class {a/a.B} does not exist.",
        ),
        ("Error: Not found; no service started.\n", "Error: Not found; no service started."),
        (
            "Exception occurred while executing 'start':\njava.lang.SecurityException: "
            "Permission Denial: starting Intent\n\tat com.android.server.Foo\n",
            "Exception occurred while executing 'start':; java.lang.SecurityException: "
            "Permission Denial: starting Intent",
        ),
        (
            "Security exception: Permission Denial: not exported from uid 1000\n",
            "Security exception: Permission Denial: not exported from uid 1000",
        ),
        ("cmd: Can't find service: activity\n", "cmd: Can't find service: activity"),
        ("Error: Unknown option: --nope\n", "Error: Unknown option: --nope"),
    ],
)
def test_a_complaint_is_a_failure_with_its_first_lines_as_the_reason(
    answer: str, reason: str
) -> None:
    assert intent_failure(answer) == reason


def test_a_reason_is_one_short_line() -> None:
    reason = intent_failure("Error: " + "x\x1b" * 400)

    assert reason is not None
    assert len(reason) <= 200
    assert reason.isprintable()
    assert reason.endswith("…")
