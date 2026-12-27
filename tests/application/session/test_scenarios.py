# SPDX-License-Identifier: Apache-2.0
"""The minimum scenarios of state machine §7.3 that apply to M3, and what surrounds them."""

import asyncio
import logging
from datetime import timedelta

import pytest

from bombarda.application.session.orchestrator import NavigationNotAvailable, SessionFailed
from bombarda.application.session.outcome import exit_code
from bombarda.application.session.parameters import SessionParameters
from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import LaunchAppCommand, SendIntentCommand, StopAppCommand
from bombarda.domain.crash import CrashKind, Severity
from bombarda.domain.errors import CommandFailed, DeviceUnavailable, UnsupportedCommand
from bombarda.domain.events import (
    AppRestarted,
    CrashDetected,
    CrashStreamGap,
    EndReason,
    PhaseChanged,
    RestartReason,
    SessionEnded,
    SessionPhase,
    SessionTimeout,
)
from bombarda.domain.session_config import NavigationMode
from tests.fakes.scripted_vector import INTENT, RESTART, SERVICE
from tests.fakes.session_world import SessionWorld

pytestmark = pytest.mark.asyncio

B = SessionPhase.BOOTSTRAP
S = SessionPhase.STRESSING
R = SessionPhase.RECOVERING
T = SessionPhase.TEARDOWN


def phases(world: SessionWorld) -> list[SessionPhase]:
    return [event.current for event in world.of(PhaseChanged)]


def slow_intents(world: SessionWorld, seconds: float = 1.0) -> None:
    world.driver.latency = lambda c: seconds if isinstance(c, SendIntentCommand) else 0.0


# -- the table of §7.3 ---------------------------------------------------------------------


async def test_a_stable_launch_and_vectors_spent_end_exhausted_before_the_budget() -> None:
    world = SessionWorld(script=[INTENT, INTENT])

    outcome = await world.run()

    assert outcome.reason is EndReason.EXHAUSTED
    assert phases(world) == [B, S, R, T]
    assert outcome.executed_commands == 2
    assert outcome.active_time < world.context.config.active_duration
    assert exit_code(outcome) == 0
    assert world.context.crashes == ()


async def test_vectors_spent_with_a_finding_exit_one() -> None:
    world = SessionWorld(script=[INTENT] * 3)
    world.crash_after_launch((1,), 6.5)

    outcome = await world.run()

    assert outcome.reason is EndReason.EXHAUSTED
    assert exit_code(outcome) == 1


async def test_a_session_with_nothing_to_try_ends_exhausted_after_the_final_cold_start() -> None:
    world = SessionWorld(script=[])

    outcome = await world.run()

    assert outcome.reason is EndReason.EXHAUSTED
    assert phases(world) == [B, S, R, T]
    assert world.count(LaunchAppCommand) == 2
    assert outcome.executed_commands == 0
    assert exit_code(outcome) == 3


async def test_nothing_to_try_with_a_crash_exits_one() -> None:
    world = SessionWorld(script=[])
    world.crash_after_launch((2,), 1.0)  # the final cold start fails once, then starts

    outcome = await world.run()

    assert outcome.reason is EndReason.EXHAUSTED
    assert exit_code(outcome) == 1


async def test_a_failure_one_second_after_the_first_two_launches_is_a_crash_loop() -> None:
    world = SessionWorld(script=[INTENT] * 3)
    world.crash_after_launch((1, 2), 1.0)

    outcome = await world.run()

    first, second = world.context.occurrences
    assert outcome.reason is EndReason.CRASH_LOOP
    assert [o.severity for o in world.context.occurrences] == [Severity.CRITICAL] * 2
    assert (first.facts.during_startup, first.facts.in_crash_loop) == (True, False)
    assert (second.facts.during_startup, second.facts.in_crash_loop) == (True, True)
    assert outcome.active_time == timedelta()
    assert phases(world) == [B, R, T]
    assert world.count(LaunchAppCommand) == 2
    assert exit_code(outcome) == 1


async def test_a_failure_at_launch_and_then_a_stable_launch_goes_on() -> None:
    world = SessionWorld(script=[INTENT, INTENT])
    world.crash_after_launch((1,), 1.0)

    outcome = await world.run()

    (startup,) = world.context.occurrences
    assert startup.facts.during_startup
    assert not startup.facts.in_crash_loop
    assert startup.severity is Severity.CRITICAL
    assert phases(world) == [B, R, S, R, T]
    assert outcome.executed_commands == 2
    assert outcome.reason is EndReason.EXHAUSTED
    # The time of the recovery before the first stable screen is setup, and active time is not.
    assert outcome.setup_time == timedelta(seconds=1 + 5)


async def test_a_failure_on_an_intent_recovers_and_is_not_a_startup() -> None:
    world = SessionWorld(script=[INTENT] * 4)
    slow_intents(world)
    world.crash_after_launch((1,), 7.5)

    outcome = await world.run()

    (crash,) = world.context.occurrences
    assert not crash.facts.during_startup
    assert crash.facts.trigger.value == "external_intent"
    assert crash.severity is Severity.MEDIUM
    assert phases(world) == [B, S, R, S, R, T]
    assert world.of(AppRestarted)[0].reason is RestartReason.AFTER_CRASH
    assert outcome.reason is EndReason.EXHAUSTED


async def test_a_startup_failure_delivered_after_the_first_command_is_still_a_startup() -> None:
    world = SessionWorld(script=[INTENT, INTENT])
    slow_intents(world)
    # It happened 1 s after the launch, and is told while the first Intent runs.
    world.call_later(5.5, lambda: world.report(seconds_ago=4.5))

    await world.run()

    (late,) = world.context.occurrences
    assert late.event.occurred_at == world.context.occurrences[0].event.occurred_at
    assert late.facts.during_startup
    assert late.severity is Severity.CRITICAL


async def test_a_late_event_from_the_previous_process_is_recorded_without_a_relaunch() -> None:
    world = SessionWorld(script=[INTENT] * 3)
    slow_intents(world)
    world.crash_after_launch((1,), 6.5)
    # At 9 s, in the settle window of the second launch, a report of the first process.
    world.call_later(9.0, lambda: world.report(seconds_ago=2.5))

    outcome = await world.run()

    assert len(world.context.occurrences) == 2
    assert world.count(LaunchAppCommand) == 3  # the first, the recovery and the final cold start
    assert outcome.reason is EndReason.EXHAUSTED


async def test_a_process_gone_with_no_event_three_times_is_a_crash_loop_with_no_finding() -> None:
    world = SessionWorld(script=[INTENT])
    world.die_after_launch((1, 2, 3), 1.0)

    outcome = await world.run()

    assert outcome.reason is EndReason.CRASH_LOOP
    assert world.context.occurrences == ()
    assert world.count(LaunchAppCommand) == 3
    assert phases(world) == [B, R, T]
    assert exit_code(outcome) == 3


async def test_a_recovery_allowance_used_up_with_no_crash_ends_on_timeout_and_is_inconclusive() -> (
    None
):
    world = SessionWorld(script=[RESTART] * 10, duration=timedelta(seconds=10))

    outcome = await world.run()

    assert outcome.reason is EndReason.TIMEOUT
    assert outcome.allowance_used_up
    assert world.context.occurrences == ()
    assert outcome.active_time >= timedelta(seconds=10)
    assert all(e.reason is RestartReason.PLANNED for e in world.of(AppRestarted))
    assert exit_code(outcome) == 3


async def test_a_non_fatal_during_stressing_is_recorded_with_no_transition() -> None:
    world = SessionWorld(script=[INTENT] * 3)
    slow_intents(world)
    world.call_later(6.5, lambda: world.crash(CrashKind.NON_FATAL))

    await world.run()

    (logged,) = world.context.occurrences
    assert logged.event.kind is CrashKind.NON_FATAL
    assert logged.severity is Severity.LOW
    assert phases(world) == [B, S, R, T]
    assert world.count(LaunchAppCommand) == 2


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        pytest.param("prepare", [B, T], id="bootstrap-preparing"),
        pytest.param(2.0, [B, T], id="bootstrap-settling"),
        pytest.param(7.0, [B, S, T], id="stressing"),
        pytest.param("recovery", [B, R, T], id="recovering"),
        pytest.param("final", [B, S, R, T], id="final-cold-start"),
    ],
)
async def test_an_interrupt_in_any_state_goes_to_teardown(
    moment: float | str, expected: list[SessionPhase]
) -> None:
    world = SessionWorld(script=[INTENT] * 5 if moment != "final" else [])
    slow_intents(world)
    if moment == "prepare":
        world.prepare_time = 10
        world.call_later(3.0, world.orchestrator.interrupt)
    elif moment == "recovery":
        world.crash_after_launch((1,), 1.0)
        world.call_later(3.0, world.orchestrator.interrupt)  # in the window of launch 2
    elif moment == "final":
        world.call_later(9.0, world.orchestrator.interrupt)  # after the drain, in the window
    else:
        assert isinstance(moment, float)
        world.call_later(moment, world.orchestrator.interrupt)

    outcome = await world.run()

    assert outcome.reason is EndReason.INTERRUPTED
    assert phases(world) == expected
    assert len(world.of(SessionEnded)) == 1
    assert world.device.listeners == []  # the watch is closed
    if moment != "prepare":
        assert isinstance(world.commands()[-1], StopAppCommand)  # the app was force-stopped
    if moment == "recovery":
        assert world.count(LaunchAppCommand) == 2  # no relaunch after the interrupt


async def test_a_second_interrupt_changes_nothing() -> None:
    world = SessionWorld(script=[INTENT] * 5)
    slow_intents(world)
    world.call_later(7.0, world.orchestrator.interrupt)
    world.call_later(7.0, world.orchestrator.interrupt)

    outcome = await world.run()

    assert outcome.reason is EndReason.INTERRUPTED
    assert len(world.of(SessionEnded)) == 1


async def test_the_device_lost_to_the_driver_ends_with_an_error_and_a_partial_outcome() -> None:
    world = SessionWorld(script=[INTENT] * 3)
    world.driver.answer(2, DeviceUnavailable("unplugged"))  # the first Intent

    outcome = await world.run()

    assert outcome.reason is EndReason.ERROR
    assert outcome.error is not None
    assert "unplugged" in outcome.error
    assert phases(world) == [B, S, T]
    assert len(world.of(SessionEnded)) == 1
    assert exit_code(outcome) == 2


async def test_the_capture_lost_ends_with_an_error() -> None:
    world = SessionWorld(script=[INTENT] * 5)
    slow_intents(world)
    world.call_later(7.0, lambda: world.opened[0].lose())

    outcome = await world.run()

    assert outcome.reason is EndReason.ERROR
    assert outcome.error is not None
    assert "capture" in outcome.error
    assert phases(world) == [B, S, T]


async def test_a_final_cold_start_that_fails_twice_is_a_crash_loop_and_not_a_timeout() -> None:
    world = SessionWorld(script=[INTENT], duration=timedelta(seconds=7))
    slow_intents(world, 4.0)
    world.crash_after_launch((2, 3), 1.0)

    outcome = await world.run()

    assert outcome.reason is EndReason.CRASH_LOOP
    assert len(world.context.occurrences) == 2
    assert world.of(SessionTimeout) == []


# -- errors in BOOTSTRAP -------------------------------------------------------------------------


async def test_a_failing_preparation_ends_with_an_error_before_anything_runs() -> None:
    world = SessionWorld(script=[INTENT])

    async def failing() -> None:
        raise CommandFailed("cannot install")

    world.orchestrator._prepare = failing  # type: ignore[assignment, misc]

    outcome = await world.run()

    assert outcome.reason is EndReason.ERROR
    assert world.commands() == []
    assert phases(world) == [B, T]


async def test_an_unexpected_error_ends_the_session_and_is_logged_masked(
    caplog: pytest.LogCaptureFixture,
) -> None:
    world = SessionWorld(script=[INTENT])

    async def broken() -> None:
        raise ZeroDivisionError("bug with hunter2-secret")

    world.orchestrator._prepare = broken  # type: ignore[assignment, misc]

    with caplog.at_level(logging.ERROR):
        outcome = await world.run()

    (ended,) = world.of(SessionEnded)
    assert ended.reason is EndReason.ERROR
    assert outcome.reason is EndReason.ERROR
    assert outcome.error == "bug with {{password}}"
    assert "Traceback" in caplog.text
    assert "ZeroDivisionError: bug with {{password}}" in caplog.text
    assert "hunter2" not in caplog.text


async def test_an_error_of_the_teardown_is_raised_and_logged_masked(
    caplog: pytest.LogCaptureFixture,
) -> None:
    world = SessionWorld(script=[])

    def broken() -> None:
        raise ZeroDivisionError("bug with hunter2-secret")

    world.orchestrator._plan.coverage = broken  # type: ignore[assignment, method-assign]

    async def prepare() -> AppMetadata:
        # The plan is built by BOOTSTRAP, which this leaves before it.
        raise CommandFailed("cannot install")

    world.orchestrator._prepare = prepare  # type: ignore[assignment, misc]

    with caplog.at_level(logging.ERROR), pytest.raises(SessionFailed) as raised:
        await world.run()

    assert str(raised.value) == "bug with {{password}}"
    assert raised.value.__context__ is None
    assert "hunter2" not in caplog.text


async def test_navigation_with_a_model_is_refused() -> None:
    with pytest.raises(NavigationNotAvailable, match="--blind"):
        SessionWorld(navigation=NavigationMode.LLM)


# -- what surrounds the table --------------------------------------------------------------------


async def test_the_clock_offset_converts_device_times_before_they_are_compared() -> None:
    for skew in (timedelta(minutes=7), timedelta(minutes=-7)):
        world = SessionWorld(script=[INTENT], skew=skew)
        world.crash_after_launch((1,), 1.0)

        outcome = await world.run()

        (crash,) = world.context.occurrences
        assert outcome.clock_offset == skew
        assert outcome.clock_uncertainty == timedelta()
        assert crash.facts.during_startup  # a startup only once it is on the host clock
        # The recorded time is host time: one second after the first launch started.
        assert crash.event.occurred_at == world.clock.utc_now() - (
            world.clock.utc_now() - world.context.history.entries[0].started_at
        ) + timedelta(seconds=1)


async def test_a_capture_gap_is_published_with_host_bounds_and_kept() -> None:
    skew = timedelta(minutes=3)
    world = SessionWorld(script=[INTENT] * 3, skew=skew)
    slow_intents(world)
    world.call_later(6.0, lambda: world.gap(start_ago=2.0, reconciled=2))

    await world.run()

    (gap,) = world.of(CrashStreamGap)
    assert world.context.gaps == (gap,)
    assert gap.reconciled == 2
    assert gap.end - gap.start == timedelta(seconds=2)
    host_now = world.clock.epoch + timedelta(seconds=6.0)
    assert gap.end == host_now


async def test_a_failure_while_the_launch_command_runs_is_judged_after_it() -> None:
    world = SessionWorld(script=[INTENT])
    world.driver.latency = lambda c: 3.0 if isinstance(c, LaunchAppCommand) else 0.0
    world.call_later(1.5, world.crash)

    await world.run()

    first = world.context.occurrences[0]
    assert first.facts.during_startup
    assert isinstance(first.history[-1].command, LaunchAppCommand)
    assert phases(world)[:2] == [B, R]


async def test_the_crash_is_saved_before_its_event_is_delivered() -> None:
    world = SessionWorld(script=[INTENT] * 2)
    slow_intents(world)
    world.crash_after_launch((1,), 6.5)
    seen: list[bool] = []

    async def check(event: CrashDetected) -> None:
        seen.append(any(o.event.id == event.crash.id for o in world.context.occurrences))

    world.bus.subscribe(CrashDetected, check)

    await world.run()

    assert seen == [True]


async def test_an_anr_restarts_after_a_hang() -> None:
    world = SessionWorld(script=[INTENT] * 3)
    slow_intents(world)
    world.call_later(6.5, lambda: world.crash(CrashKind.ANR))

    await world.run()

    assert world.of(AppRestarted)[0].reason is RestartReason.AFTER_HANG
    assert world.context.occurrences[0].severity is Severity.MEDIUM


async def test_the_session_times_out_after_at_most_one_command_and_does_a_final_cold_start() -> (
    None
):
    world = SessionWorld(script=[INTENT] * 20, duration=timedelta(seconds=10))
    slow_intents(world, 4.0)

    outcome = await world.run()

    assert outcome.reason is EndReason.TIMEOUT
    assert timedelta(seconds=10) <= outcome.active_time <= timedelta(seconds=14)
    (timeout,) = world.of(SessionTimeout)
    assert timeout.active_elapsed == outcome.active_time
    assert world.count(LaunchAppCommand) == 2
    assert phases(world) == [B, S, R, T]
    assert exit_code(outcome) == 0


async def test_a_failure_and_a_timeout_together_record_the_crash_and_end_on_timeout() -> None:
    world = SessionWorld(script=[INTENT] * 20, duration=timedelta(seconds=4))
    slow_intents(world, 2.0)
    world.crash_after_launch((1,), 8.0)  # during the Intent that spends the budget

    outcome = await world.run()

    assert outcome.reason is EndReason.TIMEOUT
    assert len(world.context.occurrences) == 1
    assert world.count(LaunchAppCommand) == 2


async def test_a_crash_in_teardown_is_recorded_and_never_relaunched() -> None:
    world = SessionWorld(script=[])

    def slow_stop() -> None:
        world.driver.latency = lambda c: 2.0 if isinstance(c, StopAppCommand) else 0.0
        world.call_later(6.0, world.crash)

    world.on_launch(2, slow_stop)

    outcome = await world.run()

    assert outcome.reason is EndReason.EXHAUSTED
    assert len(world.context.occurrences) == 1
    assert world.count(LaunchAppCommand) == 2


# -- failed commands -----------------------------------------------------------------------------


async def test_a_vector_that_the_driver_cannot_run_is_disabled() -> None:
    world = SessionWorld(script=[INTENT] * 3)
    world.driver.answer(2, UnsupportedCommand("no intents here"))

    outcome = await world.run()

    assert outcome.disabled_vectors == ("scripted",)
    assert outcome.executed_commands == 0
    assert outcome.reason is EndReason.EXHAUSTED
    assert exit_code(outcome) == 3


async def test_five_commands_that_fail_in_a_row_end_with_an_error() -> None:
    world = SessionWorld(script=[INTENT] * 8)
    for position in range(2, 7):
        world.driver.answer(position, CommandFailed("adb died"))

    outcome = await world.run()

    assert outcome.reason is EndReason.ERROR
    assert outcome.error is not None
    assert "5 commands" in outcome.error
    assert outcome.executed_commands == 5
    assert [entry.result.status for entry in world.context.history.entries if entry.sequence >= 2][
        :5
    ] == [CommandStatus.FAILED] * 5


async def test_a_failed_command_that_is_followed_by_a_good_one_does_not_add_up() -> None:
    world = SessionWorld(script=[INTENT] * 8)
    for position in (2, 3, 4, 5):
        world.driver.answer(position, CommandFailed("hiccup"))
    world.driver.answer(7, CommandFailed("hiccup"))

    outcome = await world.run()

    assert outcome.reason is EndReason.EXHAUSTED


async def test_refused_intents_never_end_the_session() -> None:
    world = SessionWorld(script=[INTENT] * 9)
    for position in range(2, 9):
        world.driver.answer(position, CommandResult(CommandStatus.FAILED, "not exported"))

    outcome = await world.run()

    assert outcome.reason is EndReason.EXHAUSTED
    assert outcome.executed_commands == 9


async def test_the_outcome_counts_the_refused_intents_and_the_service_ones() -> None:
    world = SessionWorld(script=[INTENT, SERVICE, SERVICE, INTENT, SERVICE])
    refusal = CommandResult(CommandStatus.FAILED, "not allowed")
    world.driver.answer(2, refusal)  # the first service
    world.driver.answer(3, refusal)  # the second service
    world.driver.answer(4, refusal)  # an activity
    world.driver.answer(5, CommandFailed("adb died"))  # raised: not a refusal

    outcome = await world.run()

    assert outcome.refused_intents == 3
    assert outcome.refused_service_intents == 2
    assert outcome.executed_commands == 5


async def test_a_session_with_no_refusal_reports_none() -> None:
    world = SessionWorld(script=[INTENT, SERVICE])

    outcome = await world.run()

    assert (outcome.refused_intents, outcome.refused_service_intents) == (0, 0)


async def test_the_failed_commands_of_a_launch_are_a_failed_launch() -> None:
    world = SessionWorld(script=[INTENT])
    world.driver.answer(1, CommandResult(CommandStatus.FAILED, "no launcher"))  # launch 1

    outcome = await world.run()

    assert outcome.reason is EndReason.EXHAUSTED  # the second launch started it
    assert phases(world) == [B, R, S, R, T]
    assert world.context.occurrences == ()


# -- the events ----------------------------------------------------------------------------------


async def test_the_phases_are_announced_with_their_previous_state() -> None:
    world = SessionWorld(script=[INTENT])

    await world.run()

    pairs = [(e.previous, e.current) for e in world.of(PhaseChanged)]
    assert pairs == [(None, B), (B, S), (S, R), (R, T)]


async def test_a_repeated_recovery_is_one_state_and_one_announcement() -> None:
    world = SessionWorld(script=[INTENT])
    world.crash_after_launch((1, 2), 1.0)
    world.die_after_launch((3,), 1.0)

    await world.run()

    assert phases(world) == [B, R, T]


async def test_the_run_is_over_once_and_cannot_be_started_again() -> None:
    world = SessionWorld(script=[])
    await world.run()

    with pytest.raises(RuntimeError, match="once"):
        await world.orchestrator.run()


async def test_cancelling_the_run_still_tears_down_and_raises_the_cancellation() -> None:
    world = SessionWorld(script=[INTENT] * 5)
    slow_intents(world)
    task = asyncio.ensure_future(world.orchestrator.run())

    def cancel() -> None:
        task.cancel()

    world.call_later(7.0, cancel)

    with pytest.raises(asyncio.CancelledError):
        await world.drive(task)

    await world.close()
    (ended,) = world.of(SessionEnded)
    assert ended.reason is EndReason.INTERRUPTED
    assert world.device.listeners == []


async def test_the_parameters_are_honored() -> None:
    world = SessionWorld(
        script=[INTENT],
        parameters=SessionParameters(settle_window=2.0, drain=0.0, recovery_limit=1),
    )
    world.die_after_launch((1,), 0.5)

    outcome = await world.run()

    assert outcome.reason is EndReason.CRASH_LOOP
    assert outcome.setup_time == timedelta(seconds=2)
    assert world.count(LaunchAppCommand) == 1
