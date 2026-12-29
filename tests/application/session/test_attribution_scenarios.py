# SPDX-License-Identifier: Apache-2.0
"""Whole sessions against a simulated app: who is blamed and what is sent again (ADR-0062).

The app runs its Intents in order, dies a set delay after one that crashes it, ignores what
arrives until it is launched again, and the crash is reported later still. No device can show
which command caused a crash; this app knows.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

from hypothesis import given, settings
from hypothesis import strategies as st

from bombarda.application.session.outcome import SessionOutcome
from bombarda.application.session.vectors import IntentVector, Step, Vector, VectorCoverage
from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import ActionCommand, LaunchAppCommand, SendIntentCommand
from bombarda.domain.crash import CrashEvent, CrashKind, CrashSource, Severity
from bombarda.domain.crash_facts import TriggerClass
from bombarda.domain.crash_group import CrashOccurrence
from bombarda.domain.errors import CommandFailed
from bombarda.domain.events import CommandExecuted, EndReason
from bombarda.domain.intent import ComponentName, IntentSpec
from bombarda.domain.intent_fuzzing import fuzz_cases
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import ChaosVector, SessionConfig
from bombarda.domain.stack_trace import StackFrame, StackTrace
from tests.fakes.dummy_app import (
    DUMMY_APP,
    IMPORT,
    ITEM,
    LABEL,
    PACKAGE,
    PROFILE,
    SYNC_SERVICE,
)
from tests.fakes.session_world import SessionWorld

SEND = 0.05  # how long one Intent takes to send
# Harmless Intents after the last case, so that its crash is seen before the pass ends.
TAIL = 80


class Does(Enum):
    NOTHING = "nothing"
    CRASH = "crash"  # with a stack that names the component
    ABORT = "abort"  # a native crash: no frame of it names a component


@dataclass(frozen=True)
class Case:
    component: ComponentName
    does: Does = Does.NOTHING


class ListVector:
    """One Intent for each case, told apart by its data."""

    name = "listed"

    def __init__(self, cases: Sequence[Case]) -> None:
        self._cases = cases
        self._position = 0

    def next(self) -> Step | None:
        if self._position >= len(self._cases):
            return None
        position = self._position
        self._position += 1
        intent = IntentSpec(component=self._cases[position].component, data_uri=f"case:{position}")
        return Step(position, SendIntentCommand(intent))

    def rewind(self, position: int) -> None:
        self._position = position

    def coverage(self) -> VectorCoverage:
        return VectorCoverage(self.name, self._position, len(self._cases), False)


def position_of(command: ActionCommand) -> int:
    assert isinstance(command, SendIntentCommand)
    assert command.intent.data_uri is not None
    return int(command.intent.data_uri.removeprefix("case:"))


class SimulatedApp:
    def __init__(
        self,
        world: SessionWorld,
        cases: Sequence[Case],
        delay: float,
        detect: float,
        unanswered: frozenset[int],
    ):
        self.world = world
        self.cases = cases
        self.delay = delay  # from the start of the Intent to the death
        self.detect = detect  # from the death to the report
        self.unanswered = unanswered  # commands that arrive and get no answer
        self.ran: list[int] = []
        self.deaths: list[int] = []  # the position that caused each crash, in order
        self._dying = False
        world.driver.reactions.append(self._receive)

    def _receive(self, command: ActionCommand, number: int) -> None:
        self._run(command)
        if number in self.unanswered:
            raise CommandFailed("no answer")

    def _run(self, command: ActionCommand) -> None:
        if isinstance(command, LaunchAppCommand):
            self._dying = False
        if not isinstance(command, SendIntentCommand) or self._dying:
            return
        position = position_of(command)
        self.ran.append(position)
        case = self.cases[position]
        if case.does is Does.NOTHING:
            return
        self._dying = True
        self.deaths.append(position)
        started = self.world.clock.utc_now() - timedelta(seconds=SEND)
        died = started + timedelta(seconds=self.delay)
        self.world.call_later(
            self.delay - SEND + self.detect, lambda: self._report(case, died, position)
        )

    def _report(self, case: Case, died: datetime, position: int) -> None:
        native = case.does is Does.ABORT
        owner = "/data/app/libdummy.so" if native else case.component.class_name
        event = CrashEvent(
            id=f"crash-{len(self.world.context.occurrences)}-{position}",
            kind=CrashKind.NATIVE if native else CrashKind.JAVA,
            package=PACKAGE,
            process=PACKAGE.value,
            pid=1,
            occurred_at=died,
            error_type="SIGSEGV" if native else "java.lang.Error",
            source=CrashSource.LOG_STREAM,
            stack=StackTrace("java.lang.Error", None, (StackFrame(owner, "run"),)),
            raw_report="",
        )
        self.world.reports += 1
        self.world.device.stop(PACKAGE)
        for _, watch in self.world.device.listeners:
            watch.receive(event)  # type: ignore[attr-defined]


@dataclass
class Run:
    app: SimulatedApp
    world: SessionWorld
    outcome: SessionOutcome

    def blamed(self) -> list[tuple[int, int]]:
        """For each crash, the position that caused it and the position blamed."""
        return [
            (cause, position_of(blamed_command(occurrence)))
            for cause, occurrence in zip(
                self.app.deaths, self.world.context.occurrences, strict=True
            )
        ]


def earliest_of_the_interval(occurrence: CrashOccurrence) -> int:
    """The position of the first Intent sent in the second before the crash."""
    since = occurrence.event.occurred_at - timedelta(seconds=1)
    return next(
        position_of(e.command)
        for e in occurrence.history
        if isinstance(e.command, SendIntentCommand) and e.started_at >= since
    )


def blamed_command(occurrence: CrashOccurrence) -> ActionCommand:
    return next(e.command for e in occurrence.history if e.sequence == occurrence.blamed)


def use_vector(world: SessionWorld, vector: Vector) -> None:
    def factory(_: AppMetadata, __: SessionConfig) -> list[Vector]:
        return [vector]

    world.orchestrator._vectors = factory  # pyright: ignore[reportPrivateUsage]


def play(
    cases: Sequence[Case],
    *,
    delay: float = 0.4,
    detect: float = 0.55,
    refused: frozenset[int] = frozenset(),
    unanswered: frozenset[int] = frozenset(),
) -> Run:
    """Run a session over `cases` and a harmless tail; `refused` are command numbers."""
    plan = [*cases, *(Case((PROFILE, LABEL, ITEM, IMPORT)[n % 4]) for n in range(TAIL))]

    async def run() -> Run:
        world = SessionWorld(duration=timedelta(hours=2))
        use_vector(world, ListVector(plan))
        world.driver.latency = lambda c: SEND if isinstance(c, SendIntentCommand) else 0.0
        app = SimulatedApp(world, plan, delay, detect, unanswered)
        for number in refused:
            world.driver.answer(number, CommandResult(CommandStatus.FAILED, "refused"))
        outcome = await world.run(limit=200_000)
        return Run(app, world, outcome)

    return asyncio.run(run())


def test_a_service_intent_that_a_dying_app_swallows_is_sent_again() -> None:
    # INT-04 as M3-10 lost it: a crash, then the only case of the service 50 ms later.
    result = play([Case(PROFILE, Does.CRASH), Case(SYNC_SERVICE, Does.CRASH)])

    assert result.app.deaths == [0, 1]
    assert result.blamed() == [(0, 0), (1, 1)]
    assert [o.severity for o in result.world.context.occurrences] == [Severity.MEDIUM] * 2


def test_a_crash_among_what_is_sent_again_loses_nothing_a_second_time() -> None:
    cases = [
        Case(PROFILE, Does.CRASH),
        Case(LABEL, Does.CRASH),
        Case(ITEM),
        Case(IMPORT),
        Case(SYNC_SERVICE, Does.CRASH),
    ]

    result = play(cases)

    assert result.app.deaths == [0, 1, 4]
    assert set(result.app.ran) >= set(range(len(cases)))


def test_a_later_intent_to_the_same_component_is_not_blamed() -> None:
    result = play([Case(PROFILE, Does.CRASH), Case(PROFILE), Case(LABEL)], delay=0.9)

    assert result.blamed() == [(0, 0)]


def test_a_crash_that_no_component_matches_is_repeated_once_and_blamed() -> None:
    cases = [
        Case(ITEM),
        Case(LABEL),
        Case(PROFILE, Does.ABORT),
        Case(IMPORT),
        Case(SYNC_SERVICE, Does.CRASH),
    ]

    result = play(cases)

    # By time first, so the last one sent takes the blame; then the range is searched.
    assert result.app.deaths == [2, 2, 4]
    assert result.blamed()[1:] == [(2, 2), (4, 4)]
    assert set(result.app.ran) >= set(range(len(cases)))


def test_a_searched_range_goes_out_apart_and_then_the_pass_speeds_up() -> None:
    result = play([Case(ITEM), Case(PROFILE, Does.ABORT), Case(LABEL)])

    starts = [
        (position_of(event.executed.command), event.executed.started_at)
        for event in result.world.of(CommandExecuted)
        if isinstance(event.executed.command, SendIntentCommand)
    ]
    again = [at for position, at in starts if position == 1][1]
    after = [at for _, at in starts if at > again]
    assert (after[0] - again).total_seconds() >= 1.0  # still searching
    assert (starts[-1][1] - starts[-2][1]).total_seconds() < 1.0


def test_an_intent_with_no_answer_can_be_blamed() -> None:
    # Command 2 is the first intent, after the force stop and the launch.
    result = play([Case(PROFILE, Does.CRASH)], unanswered=frozenset({2}))

    assert result.blamed() == [(0, 0)]


def test_a_refused_intent_is_not_blamed() -> None:
    # The app never got command 3: the crash belongs to the one before.
    result = play([Case(PROFILE, Does.CRASH), Case(PROFILE)], refused=frozenset({3}))

    assert result.blamed() == [(0, 0)]


def test_the_facts_are_those_of_the_blamed_command() -> None:
    result = play([Case(PROFILE, Does.CRASH), Case(LABEL)])

    facts = result.world.context.occurrences[0].facts
    assert facts.trigger is TriggerClass.EXTERNAL_INTENT
    assert (facts.during_startup, facts.in_crash_loop) == (False, False)


CASES = st.lists(
    st.builds(
        Case,
        st.sampled_from([PROFILE, LABEL, ITEM, SYNC_SERVICE]),
        st.sampled_from([Does.NOTHING, Does.NOTHING, Does.CRASH, Does.ABORT]),
    ),
    max_size=14,
)


@settings(max_examples=60, deadline=None)
@given(
    CASES,
    st.sampled_from([0.1, 0.25, 0.45, 0.7, 0.95]),
    st.sampled_from([0.05, 0.55, 2.5]),
)
def test_every_crash_is_blamed_nothing_is_lost_and_the_pass_moves_on(
    cases: list[Case], delay: float, detect: float
) -> None:
    result = play(cases, delay=delay, detect=detect)

    assert result.outcome.reason is EndReason.EXHAUSTED
    assert set(result.app.ran) == set(range(len(cases) + TAIL))
    blamed = result.blamed()
    for position, case in enumerate(cases):
        found = [on for cause, on in blamed if cause == position]
        if case.does is Does.CRASH:
            assert found == [position]
        elif case.does is Does.ABORT:
            assert 1 <= len(found) <= 2  # repeated at most once
            if found[-1] != position:
                # Only the first of its interval: it is not sent again, so the time stands.
                [occurrence] = [
                    o
                    for cause, o in zip(
                        result.app.deaths, result.world.context.occurrences, strict=True
                    )
                    if cause == position
                ]
                assert earliest_of_the_interval(occurrence) == position


def test_keeping_intents_apart_does_not_change_the_order_of_a_seed() -> None:
    safe = frozenset({ChaosVector.INTENT_FUZZING_SAFE})

    async def run() -> list[ActionCommand]:
        world = SessionWorld(duration=timedelta(seconds=20))
        use_vector(world, IntentVector(DUMMY_APP, world.context.config, safe))
        await world.run(limit=200_000)
        return [c for c in world.commands() if isinstance(c, SendIntentCommand)]

    sent = asyncio.run(run())

    cases = fuzz_cases(DUMMY_APP, Seed(7), safe)
    assert len(sent) > 40
    assert sent == [next(cases)[1].command for _ in sent]
