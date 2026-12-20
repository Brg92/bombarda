# SPDX-License-Identifier: Apache-2.0
"""The seeded intent generator (ADR-0051), on hand-built values only."""

from collections.abc import Sequence
from dataclasses import replace
from itertools import islice

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from bombarda.domain.app_metadata import AppMetadata, EntryPoint
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import PackageName
from bombarda.domain.intent import ComponentKind, ComponentName, ExtraType, IntentExtra, IntentSpec
from bombarda.domain.intent_fuzzing import (
    DEFAULT_EXTRA_KEYS,
    MAX_LIST_ITEMS,
    MAX_VALUE_LENGTH,
    FuzzCase,
    fuzz_cases,
    pass_length,
)
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import ChaosVector
from bombarda.domain.ui_stack import UiStack
from tests.fakes.dummy_app import (
    DUMMY_APP,
    IMPORT,
    ITEM,
    LABEL,
    PROFILE,
    SAFE_PROFILE,
    SYNC,
    SYNC_SERVICE,
    VIEW,
)

SAFE = ChaosVector.INTENT_FUZZING_SAFE
FULL = ChaosVector.INTENT_FUZZING_FULL
BOTH = frozenset({SAFE, FULL})
LIGHT = frozenset({SAFE})
SEED = Seed(42)
_Fields = tuple[ComponentKind, bool, tuple[str, ...], tuple[str, ...], str | None]

SEEDS = st.integers(0, 2**63 - 1).map(Seed)
LINKS = st.lists(
    st.sampled_from(
        [
            "dummy://item",
            "dummy://item/{id}",
            "app://host/*",
            "https://example.test/p*",
            "https://example.test/a/b",
            "scheme:",
            "app://host.*",
        ]
    ),
    max_size=2,
    unique=True,
).map(tuple)
ACTIONS = st.lists(
    st.sampled_from([VIEW, SYNC, "android.intent.action.SEND", "x.y"]), max_size=3, unique=True
).map(tuple)
ENTRY_FIELDS = st.tuples(
    st.sampled_from(ComponentKind),
    st.booleans(),
    ACTIONS,
    LINKS,
    st.none() | st.just("android.permission.CAMERA"),
)


def _metadata(entries: Sequence[_Fields]) -> AppMetadata:
    package = PackageName("com.example.app")
    return AppMetadata(
        package=package,
        version_name=None,
        version_code=1,
        target_api_level=34,
        debuggable=False,
        entry_points=tuple(
            EntryPoint(
                ComponentName(package, f"com.example.app.C{index}", kind),
                exported,
                actions,
                links,
                permission,
            )
            for index, (kind, exported, actions, links, permission) in enumerate(entries)
        ),
        permissions=(),
        ui_stacks=frozenset({UiStack.UNKNOWN}),
        native_libraries=(),
        namespaces=(),
    )


APPS = st.lists(ENTRY_FIELDS, max_size=5).map(_metadata)


def _identity(case: FuzzCase) -> tuple[str, str, str]:
    component = case.command.intent.component
    assert component is not None
    return component.class_name, case.mutation, case.variant


def _systematic(
    metadata: AppMetadata, seed: Seed = SEED, vectors: frozenset[ChaosVector] = BOTH
) -> list[FuzzCase]:
    length = pass_length(metadata, vectors)
    return [case for _, case in islice(fuzz_cases(metadata, seed, vectors), length)]


def _find(
    cases: list[FuzzCase], component: ComponentName, mutation: str, variant: str = ""
) -> FuzzCase:
    (found,) = [
        case
        for case in cases
        if case.command.intent.component == component
        and case.mutation == mutation
        and case.variant == variant
    ]
    return found


# --- the oracle: the catalogue entries of the dummy app ------------------------------------
# The generated intents are those of the "Triggers" table of fixtures/dummy-app/README.md, but
# for two differences: they carry no `-S` (restarting the app is the session's choice, M3-8a),
# and INT-05, DL-01 and DL-02 name the component with `-n`, where the README sends an implicit
# `-a VIEW -d <uri>` intent that another app could answer (ADR-0051).


@pytest.fixture(scope="module")
def dummy_pass() -> list[FuzzCase]:
    return _systematic(DUMMY_APP)


def test_int_01_a_component_alone(dummy_pass: list[FuzzCase]) -> None:
    case = _find(dummy_pass, PROFILE, "bare_component")

    assert case.command.intent == IntentSpec(component=PROFILE)
    assert case.vector is SAFE


def test_int_02_an_extra_of_the_wrong_type(dummy_pass: list[FuzzCase]) -> None:
    case = _find(dummy_pass, LABEL, "extra_wrong_type", "label:int")

    assert case.command.intent == IntentSpec(
        component=LABEL, extras=(IntentExtra("label", ExtraType.INT, 7),)
    )
    assert case.vector is SAFE


def test_int_04_a_service_without_an_action(dummy_pass: list[FuzzCase]) -> None:
    case = _find(dummy_pass, SYNC_SERVICE, "no_action")

    assert case.command.intent == IntentSpec(component=SYNC_SERVICE)
    assert SYNC in next(e for e in DUMMY_APP.entry_points if e.component == SYNC_SERVICE).actions
    assert case.vector is SAFE


def test_int_05_a_segment_without_key_value_on_the_import_link(dummy_pass: list[FuzzCase]) -> None:
    case = _find(dummy_pass, IMPORT, "link_text_segment", "dummy://import")

    assert case.command.intent == IntentSpec(
        action=VIEW, component=IMPORT, data_uri="dummy://import/abc"
    )
    assert "=" not in "abc"  # the segment has no key=value
    assert case.vector is SAFE


def test_dl_01_a_non_numeric_id_on_the_item_link(dummy_pass: list[FuzzCase]) -> None:
    case = _find(dummy_pass, ITEM, "link_text_segment", "dummy://item")

    assert case.command.intent == IntentSpec(
        action=VIEW, component=ITEM, data_uri="dummy://item/abc"
    )
    assert not "abc".isdigit()
    assert case.vector is SAFE


def test_dl_02_the_item_link_without_its_segment(dummy_pass: list[FuzzCase]) -> None:
    case = _find(dummy_pass, ITEM, "link_as_written", "dummy://item")

    assert case.command.intent == IntentSpec(action=VIEW, component=ITEM, data_uri="dummy://item")
    assert case.vector is SAFE


def test_ctrl_01_is_targeted_too(dummy_pass: list[FuzzCase]) -> None:
    targeted = {
        case.mutation for case in dummy_pass if case.command.intent.component == SAFE_PROFILE
    }

    assert {"bare_component", "extra_wrong_type", "extra_empty_string"} <= targeted
    _find(dummy_pass, SAFE_PROFILE, "extra_wrong_type", "name:int")
    _find(dummy_pass, SAFE_PROFILE, "extra_wrong_type", "label:int")


def test_the_launcher_is_targeted_with_its_declared_action(dummy_pass: list[FuzzCase]) -> None:
    case = _find(
        dummy_pass,
        DUMMY_APP.entry_points[3].component,
        "declared_action",
        "android.intent.action.MAIN",
    )

    assert case.command.intent.action == "android.intent.action.MAIN"


def test_light_has_no_full_case_and_maxima_adds_them() -> None:
    light = {_identity(case) for case in _systematic(DUMMY_APP, vectors=LIGHT)}
    both = _systematic(DUMMY_APP, vectors=BOTH)

    assert {case.vector for case in _systematic(DUMMY_APP, vectors=LIGHT)} == {SAFE}
    assert light < {_identity(case) for case in both}
    assert {case.vector for case in both} == {SAFE, FULL}
    assert {case.mutation for case in both if case.vector is FULL} >= {
        "extra_oversized",
        "flags_anomalous",
        "extra_long_list",
        "extra_control_chars",
        "data_oversized",
        "action_oversized",
    }


def test_the_cases_that_need_no_key_come_before_the_per_key_ones() -> None:
    cases = _systematic(DUMMY_APP, vectors=LIGHT)
    flags = [case.mutation.startswith("extra_") for case in cases]

    assert flags == sorted(flags)
    assert flags.count(False) == 99  # the structural cases of the dummy app: INT-01 is among them


def test_the_systematic_pass_of_the_dummy_app_is_pinned() -> None:
    # Changing the order or the derivation breaks the reproduction of old runs: it needs a
    # note in ADR-0051.
    got = [
        (position, case.mutation, case.variant, _identity(case)[0].rsplit(".", 1)[1])
        for position, case in islice(fuzz_cases(DUMMY_APP, Seed(42), BOTH), 8)
    ]

    assert got == PINNED_PREFIX


PINNED_PREFIX = [
    (0, "flags_anomalous", "clear_top_single_top", "ProfileActivity"),
    (1, "link_hostile_segment", "dummy://item:?x=1", "ItemActivity"),
    (2, "flags_anomalous", "all_bits", "ItemActivity"),
    (3, "link_equals_segment", "dummy://import:k=", "ImportActivity"),
    (4, "flags_anomalous", "clear_top_single_top", "LabelActivity"),
    (5, "declared_action", "android.intent.action.VIEW", "ImportActivity"),
    (6, "link_hostile_segment", "dummy://import:?x=1", "ImportActivity"),
    (7, "flags_anomalous", "no_history_exclude_from_recents", "LabelActivity"),
]


# --- shape of the sequence ---------------------------------------------------------------


def test_an_app_with_nothing_to_try_gives_an_empty_sequence() -> None:
    nothing = replace(
        DUMMY_APP,
        entry_points=(
            EntryPoint(LABEL, False),
            EntryPoint(
                replace(LABEL, class_name="dev.bombarda.dummy.P", kind=ComponentKind.PROVIDER), True
            ),
        ),
    )

    assert list(fuzz_cases(nothing, Seed(1), BOTH)) == []
    assert list(fuzz_cases(DUMMY_APP, Seed(1), frozenset())) == []
    assert pass_length(nothing, BOTH) == 0


def test_a_negative_position_is_refused() -> None:
    with pytest.raises(InvariantViolation, match="position"):
        fuzz_cases(DUMMY_APP, Seed(1), BOTH, start=-1)


def test_the_extra_keys_are_a_parameter() -> None:
    cases = [
        case
        for _, case in islice(
            fuzz_cases(DUMMY_APP, Seed(1), LIGHT, extra_keys=("only",)),
            pass_length(DUMMY_APP, LIGHT, ("only",)),
        )
    ]

    assert {case.variant.split(":")[0] for case in cases if case.mutation == "extra_null"} == {
        "only"
    }
    assert len(DEFAULT_EXTRA_KEYS) > 1


def test_positions_are_consecutive_across_the_two_phases() -> None:
    length = pass_length(DUMMY_APP, BOTH)

    positions = [
        position for position, _ in islice(fuzz_cases(DUMMY_APP, Seed(3), BOTH), length + 50)
    ]

    assert positions == list(range(length + 50))


def test_the_random_phase_draws_values_again() -> None:
    length = pass_length(DUMMY_APP, BOTH)
    systematic = {_identity(case) for case in _systematic(DUMMY_APP)}

    random_phase = [
        case for _, case in islice(fuzz_cases(DUMMY_APP, Seed(3), BOTH, start=length), 400)
    ]

    assert {_identity(case) for case in random_phase} <= systematic
    assert len({case.command for case in random_phase}) > 100


def test_a_scheme_alone_a_wildcard_and_a_placeholder_are_filled() -> None:
    entries = [
        (ComponentKind.ACTIVITY, True, (VIEW,), ("scheme:", "app://h/*", "dummy://item/{id}"), None)
    ]
    cases = _systematic(_metadata(entries), vectors=LIGHT)

    data = {case.command.intent.data_uri for case in cases if case.mutation == "link_text_segment"}
    missing = {
        case.command.intent.data_uri for case in cases if case.mutation == "link_missing_segment"
    }
    schemes = {
        case.command.intent.data_uri for case in cases if case.mutation == "link_unexpected_scheme"
    }
    hosts = {
        case.command.intent.data_uri for case in cases if case.mutation == "link_unexpected_host"
    }

    assert data == {"scheme:abc", "app://h/abc", "dummy://item/abc"}
    assert missing == {"app://h", "dummy://item"}
    assert "bombarda-unexpected:" in schemes
    assert "bombarda-unexpected://h/1" in schemes
    assert hosts == {"app://unexpected.invalid/1", "dummy://unexpected.invalid/1"}


def test_a_link_with_a_path_loses_its_last_segment() -> None:
    entries = [(ComponentKind.ACTIVITY, True, (), ("https://example.test/a/b",), None)]

    cases = _systematic(_metadata(entries), vectors=LIGHT)

    missing = [case for case in cases if case.mutation == "link_missing_segment"]
    assert [case.command.intent.data_uri for case in missing] == ["https://example.test/a"]
    assert missing[0].command.intent.action is None


def test_the_numbers_of_the_links_are_the_edges_of_a_long() -> None:
    cases = _systematic(DUMMY_APP, vectors=LIGHT)

    uris = {
        case.mutation: case.command.intent.data_uri
        for case in cases
        if case.command.intent.component == ITEM and case.variant == "dummy://item"
    }

    assert uris["link_negative_number"] == "dummy://item/-1"
    assert uris["link_overflow_number"] == f"dummy://item/{2**63}"
    assert uris["link_empty_segment"] == "dummy://item/"


# --- properties ----------------------------------------------------------------------------


@given(APPS, SEEDS, st.sampled_from([LIGHT, BOTH]), st.integers(0, 80))
def test_the_same_arguments_give_the_same_sequence(
    metadata: AppMetadata, seed: Seed, vectors: frozenset[ChaosVector], start: int
) -> None:
    first = list(islice(fuzz_cases(metadata, seed, vectors, start), 40))
    again = list(islice(fuzz_cases(metadata, seed, vectors, start), 40))

    assert first == again


@given(APPS, SEEDS, st.sampled_from([LIGHT, BOTH]), st.integers(0, 120))
def test_resuming_gives_the_tail_of_the_whole_sequence(
    metadata: AppMetadata, seed: Seed, vectors: frozenset[ChaosVector], start: int
) -> None:
    whole = list(islice(fuzz_cases(metadata, seed, vectors), start + 30))

    resumed = list(islice(fuzz_cases(metadata, seed, vectors, start), 30))

    assert resumed == whole[start:]


@given(APPS, SEEDS, SEEDS)
def test_different_seeds_give_different_sequences(metadata: AppMetadata, a: Seed, b: Seed) -> None:
    assume(a != b)
    assume(pass_length(metadata, BOTH) >= 10)

    first = list(islice(fuzz_cases(metadata, a, BOTH), 40))
    second = list(islice(fuzz_cases(metadata, b, BOTH), 40))

    assert first != second


@given(APPS, SEEDS, st.sampled_from([LIGHT, BOTH]))
def test_only_exported_components_of_the_package_and_only_safe_ones_when_asked(
    metadata: AppMetadata, seed: Seed, vectors: frozenset[ChaosVector]
) -> None:
    entries = {entry.component: entry for entry in metadata.entry_points}

    for _, case in islice(fuzz_cases(metadata, seed, vectors), pass_length(metadata, vectors) + 30):
        component = case.command.intent.component
        assert component is not None
        assert component.package == metadata.package
        entry = entries[component]
        assert entry.exported
        assert component.kind is not ComponentKind.PROVIDER
        assert case.vector in vectors
        if case.vector is SAFE:
            assert entry.permission is None
            assert component.kind is not ComponentKind.RECEIVER


@given(APPS, SEEDS, SEEDS)
def test_the_pass_holds_each_case_once_whatever_the_seed(
    metadata: AppMetadata, a: Seed, b: Seed
) -> None:
    first = [_identity(case) for case in _systematic(metadata, a)]
    second = [_identity(case) for case in _systematic(metadata, b)]

    assert len(set(first)) == len(first)
    assert sorted(first) == sorted(second)


@given(APPS, SEEDS)
def test_the_pass_does_not_depend_on_the_order_of_the_metadata(
    metadata: AppMetadata, seed: Seed
) -> None:
    reversed_metadata = replace(metadata, entry_points=tuple(reversed(metadata.entry_points)))

    assert _systematic(metadata, seed) == _systematic(reversed_metadata, seed)


@given(APPS, SEEDS)
def test_no_value_is_out_of_bounds(metadata: AppMetadata, seed: Seed) -> None:
    cases = islice(fuzz_cases(metadata, seed, BOTH), pass_length(metadata, BOTH) + 60)
    for _, case in cases:
        intent = case.command.intent
        texts = [intent.action or "", intent.data_uri or "", *intent.categories]
        for extra in intent.extras:
            texts.append(extra.key)
            value = extra.value
            if isinstance(value, str):
                texts.append(value)
            elif isinstance(value, tuple):
                assert len(value) <= MAX_LIST_ITEMS
                texts.extend(item for item in value if isinstance(item, str))
                for item in value:
                    if isinstance(item, int):
                        assert -(2**31) <= item < 2**31
            if extra.type is ExtraType.INT:
                assert isinstance(value, int)
                assert -(2**31) <= value < 2**31
            if extra.type is ExtraType.LONG:
                assert isinstance(value, int)
                assert -(2**63) <= value < 2**63
        for text in texts:
            assert len(text) <= MAX_VALUE_LENGTH
            assert "\x00" not in text
        assert 0 <= intent.flags < 2**31


def test_a_link_with_no_scheme_gets_no_scheme_or_host_case() -> None:
    entries = [(ComponentKind.ACTIVITY, True, (), ("not-a-link",), None)]

    cases = _systematic(_metadata(entries), vectors=LIGHT)

    mutations = {case.mutation for case in cases}
    assert "link_as_written" in mutations
    assert not {"link_unexpected_scheme", "link_unexpected_host"} & mutations
