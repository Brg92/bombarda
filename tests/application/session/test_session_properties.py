# SPDX-License-Identifier: Apache-2.0
"""The invariants of state machine §7.1 over random scripts of failures, refusals and interrupts."""

import asyncio
from dataclasses import dataclass
from datetime import timedelta
from itertools import pairwise

from hypothesis import given, settings
from hypothesis import strategies as st

from bombarda.application.session.outcome import SessionOutcome, exit_code
from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import LaunchAppCommand, SendIntentCommand, StopAppCommand
from bombarda.domain.crash import CrashKind
from bombarda.domain.events import (
    CommandExecuted,
    CrashDetected,
    EndReason,
    PhaseChanged,
    SessionEnded,
    SessionPhase,
)
from tests.fakes.scripted_vector import INTENT, RESTART
from tests.fakes.session_world import SessionWorld

B = SessionPhase.BOOTSTRAP
S = SessionPhase.STRESSING
R = SessionPhase.RECOVERING
T = SessionPhase.TEARDOWN

ALLOWED = {
    (None, B),
    (B, S),
    (B, R),
    (B, T),
    (S, R),
    (S, T),
    (R, S),
    (R, T),
}
SETTLE = 5.0
KINDS = {"crash": CrashKind.JAVA, "anr": CrashKind.ANR, "native": CrashKind.NATIVE}


def seconds(low: float, high: float) -> st.SearchStrategy[float]:
    """A time in half seconds."""
    return st.integers(int(low * 2), int(high * 2)).map(lambda halves: halves / 2)


@dataclass(frozen=True)
class Case:
    duration: int
    script: list[str]
    # By launch number from 1: nothing, or what happens to the app and when.
    launches: list[tuple[str, float] | None]
    refused: set[int]
    non_fatal: list[float]
    stale: list[float]
    interrupt: float | None


CASES = st.builds(
    Case,
    duration=st.sampled_from([10, 20, 40]),
    script=st.lists(st.sampled_from([INTENT, INTENT, INTENT, RESTART]), max_size=7),
    launches=st.lists(
        st.none() | st.tuples(st.sampled_from(["crash", "anr", "native", "die"]), seconds(0.5, 8)),
        max_size=8,
    ),
    refused=st.sets(st.integers(2, 14), max_size=6),
    non_fatal=st.lists(seconds(1, 40), max_size=3),
    stale=st.lists(seconds(1, 40), max_size=3),
    interrupt=st.none() | seconds(0.5, 45),
)


def play(case: Case, *, with_stale: bool = True, with_failures: bool = True) -> SessionWorld:
    """Run the case on a new world and return it, with its bus delivered."""
    result: list[SessionWorld] = []

    async def run() -> None:
        world = SessionWorld(duration=timedelta(seconds=case.duration), script=case.script)
        world.driver.latency = lambda c: 1.0 if isinstance(c, SendIntentCommand) else 0.0
        if with_failures:
            for number, action in enumerate(case.launches, start=1):
                if action is None:
                    continue
                kind, delay = action
                if kind == "die":
                    world.die_after_launch((number,), delay)
                else:
                    world.crash_after_launch((number,), delay, KINDS[kind])
            for position in case.refused:
                world.driver.answer(position, CommandResult(CommandStatus.FAILED, "refused"))
            for moment in case.non_fatal:
                world.call_later(moment, lambda: world.crash(CrashKind.NON_FATAL))
            if case.interrupt is not None:
                world.call_later(case.interrupt, world.orchestrator.interrupt)
        if with_stale:
            for moment in case.stale:
                world.call_later(moment, world.report_stale)
        world.outcome = await world.run()  # type: ignore[attr-defined]
        result.append(world)

    asyncio.run(run())
    return result[0]


def outcome_of(world: SessionWorld) -> SessionOutcome:
    return world.outcome  # type: ignore[attr-defined, no-any-return]


@settings(max_examples=60)
@given(CASES)
def test_the_machine_keeps_its_invariants(case: Case) -> None:
    world = play(case)
    outcome = outcome_of(world)
    entered = world.of(PhaseChanged)

    # V-1: only the transitions of §3, each announced from the state it leaves.
    assert entered[0].previous is None
    for earlier, later in pairwise(entered):
        assert later.previous == earlier.current
    assert {(e.previous, e.current) for e in entered} <= ALLOWED

    # V-2: one `TEARDOWN`, one `SessionEnded`, and nothing after it.
    assert [e.current for e in entered].count(T) == 1
    assert len(world.of(SessionEnded)) == 1
    assert isinstance(world.events[-1], SessionEnded)
    assert world.of(SessionEnded)[0].reason is outcome.reason

    # V-3: the watch is open before the first command, and closed at the end.
    assert world.executed_at_open == 0
    assert world.device.listeners == []

    # V-4 and V-6: who may issue what.
    executed = world.commands()
    for index, command in enumerate(executed):
        if isinstance(command, LaunchAppCommand):
            assert index > 0
            assert isinstance(executed[index - 1], StopAppCommand)
    phase: SessionPhase | None = None
    for event in world.events:
        if isinstance(event, PhaseChanged):
            phase = event.current
        elif isinstance(event, CommandExecuted):
            command = event.executed.command
            if isinstance(command, LaunchAppCommand):
                assert phase in (B, R)
            if phase is R:
                assert isinstance(command, LaunchAppCommand | StopAppCommand)
            if phase is T:
                assert isinstance(command, StopAppCommand)

    # V-5: every crash that reached the watch became exactly one occurrence.
    assert len(world.of(CrashDetected)) == len(world.context.occurrences) == world.reports
    assert sum(len(g.occurrences) for g in world.context.crashes) == world.reports

    # V-8: active time does not advance in setup or teardown, and overshoots by one command.
    setup, active, total = outcome.setup_time, outcome.active_time, outcome.total_time
    assert setup + active <= total
    assert active <= timedelta(seconds=case.duration + SETTLE + 1)

    # V-12: `TIMEOUT` and `EXHAUSTED` come only after the final cold start.
    if outcome.reason in (EndReason.TIMEOUT, EndReason.EXHAUSTED):
        assert entered[-2].current is R

    assert exit_code(outcome) in {0, 1, 2, 3}


@settings(max_examples=40)
@given(CASES)
def test_a_failure_older_than_the_latest_launch_never_causes_a_transition(case: Case) -> None:
    quiet = Case(case.duration, case.script, [], set(), [], case.stale, None)
    base = play(quiet, with_stale=False)
    noisy = play(quiet, with_stale=True)

    assert noisy.commands() == base.commands()
    assert [e.current for e in noisy.of(PhaseChanged)] == [e.current for e in base.of(PhaseChanged)]
    # What the watch got is recorded, and none of it is a current failure.
    assert len(noisy.context.occurrences) == noisy.reports
    assert len(base.context.occurrences) == 0
    assert outcome_of(noisy).reason is outcome_of(base).reason
