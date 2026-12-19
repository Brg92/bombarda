# SPDX-License-Identifier: Apache-2.0
"""Hypothesis strategies that build valid commands, shared by the domain tests."""

from datetime import timedelta

from hypothesis import strategies as st

from bombarda.domain.commands import (
    ActionCommand,
    BackCommand,
    BackgroundAppCommand,
    ClearAppDataCommand,
    ForegroundAppCommand,
    GrantPermissionCommand,
    InputTextCommand,
    KillProcessCommand,
    LaunchAppCommand,
    LongPressCommand,
    NetworkState,
    Orientation,
    RevokePermissionCommand,
    RotateCommand,
    SendIntentCommand,
    SetNetworkCommand,
    StopAppCommand,
    SwipeCommand,
    TapBurstCommand,
    TapCommand,
)
from bombarda.domain.geometry import Coordinates
from bombarda.domain.identity import PackageName
from bombarda.domain.intent import (
    ComponentKind,
    ComponentName,
    ExtraType,
    ExtraValue,
    IntentExtra,
    IntentSpec,
)
from bombarda.domain.secret import Placeholder, TextTemplate
from bombarda.domain.ui_tree import NodeSelector

OPTIONAL_TEXT = st.none() | st.text()
POINTS = st.builds(Coordinates, st.integers(0, 10_000), st.integers(0, 10_000))
SELECTORS = st.none() | st.tuples(
    OPTIONAL_TEXT, OPTIONAL_TEXT, OPTIONAL_TEXT, st.integers(min_value=0)
).filter(lambda fields: any(fields[:3])).map(lambda fields: NodeSelector(*fields))
DURATIONS = st.timedeltas(min_value=timedelta(microseconds=1))
PERMISSIONS = st.text(min_size=1)
TEMPLATES = st.lists(st.text() | st.sampled_from(Placeholder)).map(
    lambda parts: TextTemplate(tuple(parts))
)

# NaN is covered on its own: it is not equal to itself once decoded.
VALUES: dict[ExtraType, st.SearchStrategy[ExtraValue]] = {
    ExtraType.STRING: st.text(),
    ExtraType.BOOLEAN: st.booleans(),
    ExtraType.INT: st.integers(),
    ExtraType.LONG: st.integers(),
    ExtraType.FLOAT: st.floats(allow_nan=False),
    ExtraType.URI: st.text(),
    ExtraType.COMPONENT: st.text(),
    ExtraType.INT_LIST: st.lists(st.integers()).map(tuple),
    ExtraType.STRING_LIST: st.lists(st.text()).map(tuple),
    ExtraType.NULL: st.none(),
}
EXTRAS = st.one_of(
    *(
        st.builds(IntentExtra, st.text(min_size=1), st.just(declared), values)
        for declared, values in VALUES.items()
    )
)
CLASS_NAMES = st.lists(st.text(alphabet="aZ0_$", min_size=1), min_size=2, max_size=4).map(".".join)
COMPONENTS = st.builds(
    ComponentName,
    st.from_regex(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*", fullmatch=True).map(PackageName),
    CLASS_NAMES,
    st.sampled_from(ComponentKind),
)
INTENTS = st.tuples(
    OPTIONAL_TEXT,
    st.none() | COMPONENTS,
    OPTIONAL_TEXT,
    st.lists(EXTRAS, max_size=4, unique_by=lambda extra: extra.key).map(tuple),
    st.lists(st.text(), max_size=3).map(tuple),
    st.integers(min_value=0),
).filter(lambda fields: any(field is not None for field in fields[:3]))

COMMANDS: dict[type[ActionCommand], st.SearchStrategy[ActionCommand]] = {
    TapCommand: st.builds(TapCommand, POINTS, SELECTORS),
    TapBurstCommand: st.builds(
        TapBurstCommand,
        POINTS,
        st.integers(min_value=2),
        st.timedeltas(min_value=timedelta()),
        SELECTORS,
    ),
    LongPressCommand: st.builds(LongPressCommand, POINTS, DURATIONS),
    SwipeCommand: st.tuples(POINTS, POINTS, DURATIONS)
    .filter(lambda fields: fields[0] != fields[1])
    .map(lambda fields: SwipeCommand(*fields)),
    InputTextCommand: st.builds(InputTextCommand, TEMPLATES, SELECTORS),
    BackCommand: st.just(BackCommand()),
    SendIntentCommand: INTENTS.map(lambda fields: SendIntentCommand(IntentSpec(*fields))),
    RotateCommand: st.builds(RotateCommand, st.sampled_from(Orientation)),
    SetNetworkCommand: st.builds(SetNetworkCommand, st.sampled_from(NetworkState)),
    RevokePermissionCommand: st.builds(RevokePermissionCommand, PERMISSIONS),
    GrantPermissionCommand: st.builds(GrantPermissionCommand, PERMISSIONS),
    LaunchAppCommand: st.just(LaunchAppCommand()),
    StopAppCommand: st.just(StopAppCommand()),
    BackgroundAppCommand: st.just(BackgroundAppCommand()),
    ForegroundAppCommand: st.just(ForegroundAppCommand()),
    KillProcessCommand: st.just(KillProcessCommand()),
    ClearAppDataCommand: st.just(ClearAppDataCommand()),
}

ANY_COMMAND: st.SearchStrategy[ActionCommand] = st.one_of(*COMMANDS.values())
