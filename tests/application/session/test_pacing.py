# SPDX-License-Identifier: Apache-2.0
"""How far apart the Intents of a pass start (ADR-0062)."""

from bombarda.application.session.pacing import Pacer
from bombarda.domain.commands import LaunchAppCommand, SendIntentCommand
from bombarda.domain.intent import IntentSpec
from tests.fakes.dummy_app import LABEL, PROFILE

TO_PROFILE = SendIntentCommand(IntentSpec(component=PROFILE))
TO_LABEL = SendIntentCommand(IntentSpec(component=LABEL))


def test_two_intents_to_one_component_start_an_interval_apart() -> None:
    pacer = Pacer(1.0)
    pacer.sent(TO_PROFILE, 10.0, paced=False)

    assert pacer.pause(TO_PROFILE, 10.25, paced=False) == 0.75
    assert pacer.pause(TO_PROFILE, 11.0, paced=False) == 0.0
    assert pacer.pause(TO_LABEL, 10.25, paced=False) == 0.0


def test_a_paced_intent_and_the_one_after_it_wait_for_the_one_before() -> None:
    pacer = Pacer(1.0)
    pacer.sent(TO_PROFILE, 10.0, paced=False)
    assert pacer.pause(TO_LABEL, 10.25, paced=True) == 0.75

    pacer.sent(TO_LABEL, 11.0, paced=True)
    assert pacer.pause(TO_PROFILE, 11.25, paced=False) == 0.75

    pacer.sent(TO_PROFILE, 12.0, paced=False)
    assert pacer.pause(TO_LABEL, 12.25, paced=False) == 0.0


def test_other_commands_never_wait() -> None:
    pacer = Pacer(1.0)
    pacer.sent(TO_PROFILE, 10.0, paced=True)
    pacer.sent(LaunchAppCommand(), 10.1, paced=False)

    assert pacer.pause(LaunchAppCommand(), 10.2, paced=False) == 0.0
    assert pacer.pause(TO_LABEL, 10.2, paced=False) > 0
