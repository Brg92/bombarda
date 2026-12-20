# SPDX-License-Identifier: Apache-2.0
"""The contract of `DeviceDriver`."""

from abc import ABC, abstractmethod
from datetime import timedelta
from pathlib import Path

import pytest

from bombarda.domain.artifact import AppArtifact
from bombarda.domain.command_result import CommandStatus
from bombarda.domain.commands import (
    ActionCommand,
    InputTextCommand,
    KillProcessCommand,
    LaunchAppCommand,
    StopAppCommand,
)
from bombarda.domain.errors import DeviceUnavailable, PortError
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.ports import DeviceDriver
from bombarda.domain.secret import Placeholder, Secret, TextTemplate

SECRETS = {
    Placeholder.USERNAME: Secret("alice-4821"),
    Placeholder.PASSWORD: Secret("s3cret-hunter2"),
}
ABSENT = DeviceId("absent-device")


class DeviceDriverHarness(ABC):
    """A driver with a connected device on which `app` is not installed yet."""

    driver: DeviceDriver
    device: DeviceId
    app: PackageName
    artifact: AppArtifact  # of `app`
    broken_artifact: AppArtifact  # files that are not a package
    incomplete_artifact: AppArtifact  # of `app`, without a part that it needs

    @abstractmethod
    async def typed_text(self) -> str:
        """Return the text of the input of `app` that has the focus.

        The app starts with an empty, focused input that is not a password field.
        """


@pytest.mark.asyncio
class DeviceDriverContract(ABC):
    @pytest.fixture
    @abstractmethod
    def harness(self, tmp_path: Path) -> DeviceDriverHarness: ...

    async def test_lists_the_connected_device_once(self, harness: DeviceDriverHarness) -> None:
        ids = [device.id for device in await harness.driver.list_devices()]

        assert ids.count(harness.device) == 1
        assert len(set(ids)) == len(ids)

    async def test_lists_no_system_app(self, harness: DeviceDriverHarness) -> None:
        # `android` is the package of the system itself. It has no dot, so it is no `PackageName`.
        assert "android" not in [app.value for app in await _packages(harness)]

    async def test_lists_each_app_once_in_order(self, harness: DeviceDriverHarness) -> None:
        names = [app.value for app in await _packages(harness)]

        assert names == sorted(set(names))

    async def test_installs_an_app_and_lists_it(self, harness: DeviceDriverHarness) -> None:
        assert harness.app not in await _packages(harness)

        assert await harness.driver.install(harness.device, harness.artifact) == harness.app
        assert harness.app in await _packages(harness)

    async def test_does_not_install_files_that_are_not_a_package(
        self, harness: DeviceDriverHarness
    ) -> None:
        with pytest.raises(PortError):
            await harness.driver.install(harness.device, harness.broken_artifact)

    async def test_does_not_install_a_set_that_is_not_complete(
        self, harness: DeviceDriverHarness
    ) -> None:
        with pytest.raises(PortError):
            await harness.driver.install(harness.device, harness.incomplete_artifact)

        assert harness.app not in await _packages(harness)

    async def test_fetches_an_installed_app_into_the_destination(
        self, harness: DeviceDriverHarness, tmp_path: Path
    ) -> None:
        await harness.driver.install(harness.device, harness.artifact)
        destination = tmp_path / "fetched"
        destination.mkdir()

        fetched = await harness.driver.fetch_artifact(harness.device, harness.app, destination)

        for path in (fetched.base, *fetched.splits):
            assert path.is_file()
            assert path.is_relative_to(destination)
        assert await harness.driver.install(harness.device, fetched) == harness.app

    async def test_cannot_fetch_an_app_that_is_not_installed(
        self, harness: DeviceDriverHarness, tmp_path: Path
    ) -> None:
        with pytest.raises(PortError):
            await harness.driver.fetch_artifact(harness.device, harness.app, tmp_path)

    @pytest.mark.parametrize("end", [StopAppCommand(), KillProcessCommand()], ids=["stop", "kill"])
    async def test_runs_the_app_from_a_launch_until_it_is_ended(
        self, harness: DeviceDriverHarness, end: ActionCommand
    ) -> None:
        await _install_and_launch(harness)
        assert await harness.driver.is_running(harness.device, harness.app)

        result = await harness.driver.execute(harness.device, harness.app, end, SECRETS)

        assert result.status is CommandStatus.DONE
        assert not await harness.driver.is_running(harness.device, harness.app)

    async def test_an_installed_app_is_not_running(self, harness: DeviceDriverHarness) -> None:
        await harness.driver.install(harness.device, harness.artifact)

        assert not await harness.driver.is_running(harness.device, harness.app)

    async def test_reads_a_device_time_in_utc_that_does_not_go_back(
        self, harness: DeviceDriverHarness
    ) -> None:
        first = await harness.driver.device_time(harness.device)
        second = await harness.driver.device_time(harness.device)

        assert first.utcoffset() == timedelta()
        assert second >= first

    async def test_types_the_values_of_the_placeholders(self, harness: DeviceDriverHarness) -> None:
        await _install_and_launch(harness)
        command = InputTextCommand(TextTemplate(("user=", Placeholder.USERNAME)))

        await harness.driver.execute(harness.device, harness.app, command, SECRETS)

        assert await harness.typed_text() == "user=alice-4821"

    async def test_types_a_literal_that_looks_like_a_placeholder_as_it_is(
        self, harness: DeviceDriverHarness
    ) -> None:
        await _install_and_launch(harness)
        command = InputTextCommand(TextTemplate(("{{password}}",)))

        await harness.driver.execute(harness.device, harness.app, command, SECRETS)

        assert await harness.typed_text() == "{{password}}"

    async def test_the_detail_of_a_result_holds_no_secret(
        self, harness: DeviceDriverHarness
    ) -> None:
        await _install_and_launch(harness)
        command = InputTextCommand(TextTemplate((Placeholder.USERNAME, Placeholder.PASSWORD)))

        result = await harness.driver.execute(harness.device, harness.app, command, SECRETS)

        for secret in SECRETS.values():
            assert secret.reveal() not in (result.detail or "")

    async def test_every_operation_needs_a_reachable_device(
        self, harness: DeviceDriverHarness, tmp_path: Path
    ) -> None:
        driver, app = harness.driver, harness.app

        with pytest.raises(DeviceUnavailable):
            await driver.list_apps(ABSENT)
        with pytest.raises(DeviceUnavailable):
            await driver.install(ABSENT, harness.artifact)
        with pytest.raises(DeviceUnavailable):
            await driver.fetch_artifact(ABSENT, app, tmp_path)
        with pytest.raises(DeviceUnavailable):
            await driver.execute(ABSENT, app, LaunchAppCommand(), SECRETS)
        with pytest.raises(DeviceUnavailable):
            await driver.is_running(ABSENT, app)
        with pytest.raises(DeviceUnavailable):
            await driver.device_time(ABSENT)


async def _packages(harness: DeviceDriverHarness) -> list[PackageName]:
    return [app.package for app in await harness.driver.list_apps(harness.device)]


async def _install_and_launch(harness: DeviceDriverHarness) -> None:
    await harness.driver.install(harness.device, harness.artifact)
    result = await harness.driver.execute(harness.device, harness.app, LaunchAppCommand(), SECRETS)
    assert result.status is CommandStatus.DONE
