# SPDX-License-Identifier: Apache-2.0
"""Sending an intent through `AndroidDriver` over a fake transport (ADR-0051)."""

import logging

import pytest

from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import SendIntentCommand
from bombarda.domain.errors import DeviceUnavailable
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.intent import ComponentKind, ComponentName, ExtraType, IntentExtra, IntentSpec
from bombarda.domain.secret import Placeholder, Secret
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from tests.fakes.adb_transport import FakeAdbDevice, FakeAdbTransport
from tests.fakes.dummy_app import LABEL, PACKAGE, PROFILE, SYNC_SERVICE

pytestmark = pytest.mark.asyncio

SERIAL = DeviceId("SERIAL1")
APP = PACKAGE


def _send(
    transport: FakeAdbTransport,
    intent: IntentSpec,
    secrets: dict[Placeholder, Secret] | None = None,
):
    return AndroidDriver(transport).execute(SERIAL, APP, SendIntentCommand(intent), secrets or {})


async def test_an_accepted_intent_is_done_and_reaches_the_device_as_arguments() -> None:
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1"))
    intent = IntentSpec(component=LABEL, extras=(IntentExtra("label", ExtraType.INT, 7),))

    result = await _send(transport, intent)

    assert result == CommandResult(CommandStatus.DONE)
    assert transport.intents == [
        ("SERIAL1", ("start", "-n", "dev.bombarda.dummy/.LabelActivity", "--ei", "label", "7"))
    ]


async def test_a_service_intent_is_started_as_a_service() -> None:
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1"))

    await _send(transport, IntentSpec(component=SYNC_SERVICE))

    assert transport.intents[0][1][0] == "start-service"


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ("Error: app is in background uid null\n", "app is in background"),
        ("Error type 3\nError: Activity class {a/b} does not exist.\n", "does not exist"),
        ("Security exception: Permission Denial\n", "Permission Denial"),
    ],
)
async def test_a_refused_intent_is_a_failed_result_not_an_exception(
    answer: str, reason: str
) -> None:
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1", intent_answer=answer))

    result = await _send(transport, IntentSpec(component=PROFILE))

    assert result.status is CommandStatus.FAILED
    assert result.detail is not None
    assert reason in result.detail


async def test_the_reason_of_a_failure_hides_the_secrets() -> None:
    answer = "Error: Permission Denial for alice-4821\n"
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1", intent_answer=answer))

    result = await _send(
        transport, IntentSpec(component=PROFILE), {Placeholder.USERNAME: Secret("alice-4821")}
    )

    assert result.detail is not None
    assert "alice-4821" not in result.detail
    assert Placeholder.USERNAME.value in result.detail


@pytest.mark.parametrize(
    "intent",
    [
        IntentSpec(action="a\x00b", component=PROFILE),
        IntentSpec(component=LABEL, extras=(IntentExtra("n", ExtraType.INT, 2**31),)),
        IntentSpec(
            component=ComponentName(PACKAGE, "dev.bombarda.dummy.P", ComponentKind.PROVIDER)
        ),
        IntentSpec(action="A" * 70_000, component=PROFILE),
    ],
)
async def test_what_cannot_be_written_is_refused_without_calling_the_device(
    intent: IntentSpec,
) -> None:
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1"))

    result = await _send(transport, intent)

    assert result.status is CommandStatus.FAILED
    assert transport.intents == []
    assert "\x00" not in (result.detail or "")


async def test_an_intent_for_another_app_is_refused_without_calling_the_device() -> None:
    other = ComponentName(
        PackageName("com.other.app"), "com.other.app.Main", ComponentKind.ACTIVITY
    )
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1"))

    result = await _send(transport, IntentSpec(component=other))

    assert result == CommandResult(
        CommandStatus.FAILED, "the intent is for com.other.app, not for dev.bombarda.dummy"
    )
    assert transport.intents == []


async def test_an_intent_with_no_component_is_sent_as_it_is() -> None:
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1"))

    result = await _send(
        transport, IntentSpec(action="android.intent.action.VIEW", data_uri="x://y")
    )

    assert result.status is CommandStatus.DONE
    assert transport.intents[0][1] == ("start", "-a", "android.intent.action.VIEW", "-d", "x://y")


async def test_no_answer_in_time_means_it_was_delivered(caplog: pytest.LogCaptureFixture) -> None:
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1", intent_answer=None))

    with caplog.at_level(logging.WARNING):
        result = await _send(transport, IntentSpec(component=PROFILE))

    assert result == CommandResult(CommandStatus.DONE)
    assert "nothing answered in time" in caplog.text


async def test_no_answer_from_a_lost_device_is_not_a_delivery() -> None:
    device = FakeAdbDevice("SERIAL1", intent_answer=None, lost_in_intent=True)

    with pytest.raises(DeviceUnavailable):
        await _send(FakeAdbTransport(device), IntentSpec(component=PROFILE))


async def test_a_crash_is_not_the_business_of_the_driver() -> None:
    # `am` prints nothing of the crash that follows: the sentinel reports it.
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1", intent_answer="Starting: Intent { }\n"))

    assert (await _send(transport, IntentSpec(component=PROFILE))).status is CommandStatus.DONE
