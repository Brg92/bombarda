# SPDX-License-Identifier: Apache-2.0
"""Mapping an installed app from its pulled files (ADR-0052).

The real Android analyzer reads recorded `aapt2` output (2.20, build-tools 36.1.0), so CI needs no
`aapt2`. With `BOMBARDA_TEST_AAPT2=1` the dummy app is mapped once more with the one of this host.
"""

import asyncio
import errno
import logging
import os
import stat
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from bombarda.application import map_target
from bombarda.application.map_target import map_installed_app
from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.artifact import AppArtifact
from bombarda.domain.errors import (
    AnalysisFailed,
    CaptureFailed,
    DeviceUnavailable,
    PortError,
)
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.ports import StaticAnalyzer
from bombarda.infrastructure.platforms.android.sdk import find_aapt2
from bombarda.infrastructure.platforms.android.static_mapper import AndroidStaticAnalyzer
from bombarda.infrastructure.platforms.android.transport.aapt2 import Aapt2Transport
from tests.fakes.apk import FakeAapt2Dumper, write_app
from tests.fakes.device import FakeDevice
from tests.fakes.device_driver import FakeDeviceDriver
from tests.fakes.static_analyzer import FakeStaticAnalyzer

ROOT = Path(__file__).parents[2]
OUTPUTS = ROOT / "tests" / "infrastructure" / "platforms" / "android" / "aapt2_outputs"
INSTALL_APP = ROOT / "fixtures" / "install-app" / "dist" / "app.apk"
DUMMY_APP = ROOT / "fixtures" / "dummy-app" / "dist" / "dummy.apk"

TEST_APP = PackageName("dev.bombarda.testapp")
DUMMY = PackageName("dev.bombarda.dummy")

pytestmark = pytest.mark.asyncio

Pull = Callable[[Path], Awaitable[AppArtifact]]


def output(name: str) -> str:
    return (OUTPUTS / f"{name}.txt").read_text(encoding="utf-8")


class RecordedDumper:
    """`aapt2` for one APK, whatever its path: the pulled copy is in a directory made on the way."""

    def __init__(self, manifest: str, resources: str | None = None) -> None:
        self._manifest = manifest
        self._resources = resources

    def dump_manifest(self, aapt2: str, apk: Path) -> str:
        return self._manifest

    def dump_resources(self, aapt2: str, apk: Path) -> str:
        if self._resources is None:
            raise PortError(f"aapt2 could not read {apk.name}: no resource table")
        return self._resources


def android_analyzer(dumper: FakeAapt2Dumper | RecordedDumper) -> AndroidStaticAnalyzer:
    return AndroidStaticAnalyzer(dumper, lambda: "/sdk/aapt2")


class PullingDriver(FakeDeviceDriver):
    """The fake driver, that notes the directory it is given and can pull in its own way."""

    def __init__(self, device: FakeDevice, pull: Pull | None = None) -> None:
        super().__init__(device)
        self.destinations: list[Path] = []
        self.modes: list[int] = []
        self._pull = pull

    async def fetch_artifact(
        self, device: DeviceId, app: PackageName, destination: Path
    ) -> AppArtifact:
        self.destinations.append(destination)
        self.modes.append(stat.S_IMODE((await asyncio.to_thread(destination.stat)).st_mode))
        if self._pull is not None:
            return await self._pull(destination)
        return await super().fetch_artifact(device, app, destination)


class WaitingAnalyzer(StaticAnalyzer):
    """Waits, until it is cancelled, on an event that is never set."""

    def __init__(self) -> None:
        self.entered = asyncio.Event()

    async def analyze(self, artifact: AppArtifact) -> AppMetadata:
        self.entered.set()
        await asyncio.Event().wait()
        raise AssertionError("not reached")


class RecordingAnalyzer(StaticAnalyzer):
    """Passes on to another analyzer and keeps what it was given."""

    def __init__(self, analyzer: StaticAnalyzer) -> None:
        self.artifacts: list[AppArtifact] = []
        self._analyzer = analyzer

    async def analyze(self, artifact: AppArtifact) -> AppMetadata:
        self.artifacts.append(artifact)
        return await self._analyzer.analyze(artifact)


def phone(*apps: PackageName) -> FakeDevice:
    return FakeDevice(apps=apps)


def scratch_dirs(root: Path) -> list[Path]:
    return sorted(root.iterdir())


# The set of an app on an x86_64 phone, as `pm path` lists it: S-02.
def write_split_set(folder: Path) -> tuple[Path, ...]:
    folder.mkdir()
    feature = output("feature-master").replace(
        "            E: meta-data (line=0)",
        "            E: activity (line=20)\n"
        '              A: http://schemas.android.com/apk/res/android:name(0x01010003)=".FeatureActivity"'
        ' (Raw: ".FeatureActivity")\n'
        "              A: http://schemas.android.com/apk/res/android:exported(0x01010010)=true\n"
        "            E: meta-data (line=0)",
        1,
    )
    return (
        write_app(folder / "base.apk", output("base-master")),
        write_app(
            folder / "split_config.x86_64.apk",
            output("base-x86_64"),
            files={"lib/x86_64/libtestapp.so": b""},
        ),
        write_app(folder / "split_config.xxhdpi.apk", output("base-xxhdpi")),
        write_app(folder / "split_config.it.apk", output("base-it")),
        write_app(folder / "split_feature.apk", feature),
        write_app(
            folder / "split_feature.config.x86_64.apk",
            output("feature-x86_64"),
            files={"lib/x86_64/libfeature.so": b""},
        ),
    )


async def test_the_native_libraries_come_from_the_abi_splits_of_the_pulled_set(
    tmp_path: Path,
) -> None:
    files = write_split_set(tmp_path / "device")
    device = phone(TEST_APP)
    device.files[TEST_APP] = files
    analyzer = RecordingAnalyzer(android_analyzer(FakeAapt2Dumper()))
    scratch = tmp_path / "scratch"
    scratch.mkdir()

    metadata = await map_installed_app(
        FakeDeviceDriver(device), analyzer, device.info.id, TEST_APP, scratch_root=scratch
    )

    assert [file.name for file in (analyzer.artifacts[0].base, *analyzer.artifacts[0].splits)] == [
        file.name for file in files
    ]
    assert metadata.native_libraries == ("libfeature.so", "libtestapp.so")
    names = [entry_point.component.class_name for entry_point in metadata.entry_points]
    assert "dev.bombarda.testapp.FeatureActivity" in names
    assert "dev.bombarda.testapp.MainActivity" in names


async def test_the_base_alone_would_miss_the_libraries_and_the_feature_component(
    tmp_path: Path,
) -> None:
    files = write_split_set(tmp_path / "device")

    metadata = await android_analyzer(FakeAapt2Dumper()).analyze(AppArtifact(files[0]))

    assert metadata.native_libraries == ()
    names = [entry_point.component.class_name for entry_point in metadata.entry_points]
    assert "dev.bombarda.testapp.FeatureActivity" not in names


async def test_maps_the_install_test_app(tmp_path: Path) -> None:
    device = phone(TEST_APP)
    device.files[TEST_APP] = (INSTALL_APP,)
    analyzer = android_analyzer(RecordedDumper(output("universal")))

    metadata = await map_installed_app(
        FakeDeviceDriver(device), analyzer, device.info.id, TEST_APP, scratch_root=tmp_path
    )

    assert metadata.package == TEST_APP
    assert metadata.version_name == "1.0"
    assert [e.component.class_name for e in metadata.entry_points] == [
        "dev.bombarda.testapp.MainActivity"
    ]


def dummy_analyzer() -> StaticAnalyzer:
    return android_analyzer(RecordedDumper(output("dummy-app"), output("dummy-app-resources")))


def check_dummy_app(metadata: AppMetadata) -> None:
    assert metadata.package == DUMMY
    entry_points = {e.component.class_name.rpartition(".")[2]: e for e in metadata.entry_points}
    # INT-01, INT-02, INT-05 and CTRL-01.
    for name in ("ProfileActivity", "LabelActivity", "ImportActivity", "SafeProfileActivity"):
        assert entry_points[name].exported
    # INT-04: a service reached by its action.
    assert entry_points["SyncService"].exported
    assert entry_points["SyncService"].component.kind.value == "service"
    assert entry_points["SyncService"].actions == ("dev.bombarda.dummy.action.SYNC",)
    # INT-05, DL-01 and DL-02: the deep links, one string per scheme and authority (ADR-0047).
    assert entry_points["ImportActivity"].deep_links == ("dummy://import",)
    assert entry_points["ItemActivity"].deep_links == ("dummy://item",)
    assert metadata.native_libraries == ("libdummy.so",)


async def test_maps_the_dummy_app_with_the_entry_points_of_the_catalog(tmp_path: Path) -> None:
    device = phone(DUMMY)
    device.files[DUMMY] = (DUMMY_APP,)

    metadata = await map_installed_app(
        FakeDeviceDriver(device),
        dummy_analyzer(),
        device.info.id,
        DUMMY,
        scratch_root=tmp_path,
    )

    check_dummy_app(metadata)


@pytest.mark.skipif(
    os.environ.get("BOMBARDA_TEST_AAPT2") != "1", reason="BOMBARDA_TEST_AAPT2 is not 1"
)
async def test_maps_the_dummy_app_with_the_aapt2_of_this_host(tmp_path: Path) -> None:
    if find_aapt2() is None:
        pytest.fail("BOMBARDA_TEST_AAPT2 is 1 but no aapt2 was found")
    device = phone(DUMMY)
    device.files[DUMMY] = (DUMMY_APP,)

    metadata = await map_installed_app(
        FakeDeviceDriver(device),
        AndroidStaticAnalyzer(Aapt2Transport()),
        device.info.id,
        DUMMY,
        scratch_root=tmp_path,
    )

    check_dummy_app(metadata)


async def test_the_scratch_directory_is_private_and_removed_after_a_success(
    tmp_path: Path,
) -> None:
    device = phone(DUMMY)
    device.files[DUMMY] = (DUMMY_APP,)
    driver = PullingDriver(device)

    await map_installed_app(driver, dummy_analyzer(), device.info.id, DUMMY, scratch_root=tmp_path)

    assert driver.modes == [0o700]
    assert driver.destinations[0].parent == tmp_path
    assert driver.destinations[0].name.startswith("bombarda-pull-")
    assert scratch_dirs(tmp_path) == []


async def test_the_scratch_directory_follows_tmpdir_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setattr("tempfile.tempdir", None)
    device = phone(DUMMY)
    device.files[DUMMY] = (DUMMY_APP,)
    driver = PullingDriver(device)

    await map_installed_app(driver, dummy_analyzer(), device.info.id, DUMMY)

    assert driver.destinations[0].parent == tmp_path
    assert scratch_dirs(tmp_path) == []


async def test_the_directory_is_removed_after_a_failed_analysis(tmp_path: Path) -> None:
    device = phone(DUMMY)
    driver = PullingDriver(device)
    analyzer = FakeStaticAnalyzer({})

    with pytest.raises(AnalysisFailed, match="cannot be analyzed"):
        await map_installed_app(driver, analyzer, device.info.id, DUMMY, scratch_root=tmp_path)

    assert driver.destinations
    assert scratch_dirs(tmp_path) == []


@pytest.mark.parametrize("failure", [CaptureFailed("cut"), DeviceUnavailable("gone")])
async def test_the_directory_is_removed_after_a_pull_that_stops_midway(
    tmp_path: Path, failure: PortError
) -> None:
    async def pull(destination: Path) -> AppArtifact:
        (destination / "base.apk").write_bytes(b"partial")
        raise failure

    device = phone(DUMMY)
    driver = PullingDriver(device, pull)

    with pytest.raises(type(failure)) as raised:
        await map_installed_app(
            driver, FakeStaticAnalyzer({}), device.info.id, DUMMY, scratch_root=tmp_path
        )

    assert raised.value is failure
    assert scratch_dirs(tmp_path) == []


async def test_an_app_that_is_not_installed_is_a_capture_failure_that_passes_through(
    tmp_path: Path,
) -> None:
    device = phone()

    with pytest.raises(CaptureFailed, match="is not installed"):
        await map_installed_app(
            FakeDeviceDriver(device),
            FakeStaticAnalyzer({}),
            device.info.id,
            DUMMY,
            scratch_root=tmp_path,
        )

    assert scratch_dirs(tmp_path) == []


async def test_files_of_another_package_are_refused_naming_both(tmp_path: Path) -> None:
    device = phone(DUMMY)
    device.files[DUMMY] = (INSTALL_APP,)
    analyzer = android_analyzer(RecordedDumper(output("universal")))

    with pytest.raises(AnalysisFailed) as raised:
        await map_installed_app(
            FakeDeviceDriver(device), analyzer, device.info.id, DUMMY, scratch_root=tmp_path
        )

    assert DUMMY.value in str(raised.value)
    assert TEST_APP.value in str(raised.value)
    assert scratch_dirs(tmp_path) == []


async def test_the_directory_is_removed_when_cancelled_during_the_pull(tmp_path: Path) -> None:
    started = asyncio.Event()

    async def pull(destination: Path) -> AppArtifact:
        (destination / "base.apk").write_bytes(b"partial")
        started.set()
        await asyncio.Event().wait()
        raise AssertionError("not reached")

    device = phone(DUMMY)
    driver = PullingDriver(device, pull)
    task = asyncio.create_task(
        map_installed_app(
            driver, FakeStaticAnalyzer({}), device.info.id, DUMMY, scratch_root=tmp_path
        )
    )
    await started.wait()
    assert len(scratch_dirs(tmp_path)) == 1

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert scratch_dirs(tmp_path) == []


async def test_the_directory_is_removed_when_cancelled_during_the_analysis(
    tmp_path: Path,
) -> None:
    device = phone(DUMMY)
    device.files[DUMMY] = (DUMMY_APP,)
    analyzer = WaitingAnalyzer()
    task = asyncio.create_task(
        map_installed_app(
            FakeDeviceDriver(device), analyzer, device.info.id, DUMMY, scratch_root=tmp_path
        )
    )
    await analyzer.entered.wait()
    assert len(scratch_dirs(tmp_path)) == 1

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert scratch_dirs(tmp_path) == []


async def test_a_failing_removal_is_logged_and_never_hides_the_original_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def refuse(path: Path) -> None:
        raise PermissionError(f"cannot remove {path.name}")

    monkeypatch.setattr(map_target.shutil, "rmtree", refuse)
    device = phone(DUMMY)

    with (
        caplog.at_level(logging.WARNING),
        pytest.raises(AnalysisFailed, match="cannot be analyzed"),
    ):
        await map_installed_app(
            FakeDeviceDriver(device),
            FakeStaticAnalyzer({}),
            device.info.id,
            DUMMY,
            scratch_root=tmp_path,
        )

    assert "were not all removed" in caplog.text
    assert "cannot remove bombarda-pull-" in caplog.text


async def test_a_failing_removal_does_not_fail_a_good_analysis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def refuse(path: Path) -> None:
        raise OSError("refused")

    monkeypatch.setattr(map_target.shutil, "rmtree", refuse)
    device = phone(DUMMY)
    device.files[DUMMY] = (DUMMY_APP,)

    with caplog.at_level(logging.WARNING):
        metadata = await map_installed_app(
            FakeDeviceDriver(device),
            dummy_analyzer(),
            device.info.id,
            DUMMY,
            scratch_root=tmp_path,
        )

    assert metadata.package == DUMMY
    assert "were not all removed" in caplog.text


def disk_full(cause: OSError) -> Pull:
    async def pull(destination: Path) -> AppArtifact:
        raise CaptureFailed("base.apk could not be copied: the disk said so") from cause

    return pull


async def test_a_full_disk_is_told_to_point_tmpdir_elsewhere_and_raised_unchanged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    device = phone(DUMMY)
    driver = PullingDriver(device, disk_full(OSError(errno.ENOSPC, "No space left on device")))

    with caplog.at_level(logging.WARNING), pytest.raises(CaptureFailed) as raised:
        await map_installed_app(
            driver, FakeStaticAnalyzer({}), device.info.id, DUMMY, scratch_root=tmp_path
        )

    assert str(raised.value) == "base.apk could not be copied: the disk said so"
    assert "TMPDIR" in caplog.text
    assert str(driver.destinations[0]) in caplog.text


async def test_another_copy_error_gets_no_disk_hint(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    device = phone(DUMMY)
    driver = PullingDriver(device, disk_full(OSError(errno.EIO, "No space left on device")))

    with caplog.at_level(logging.WARNING), pytest.raises(CaptureFailed):
        await map_installed_app(
            driver, FakeStaticAnalyzer({}), device.info.id, DUMMY, scratch_root=tmp_path
        )

    assert "TMPDIR" not in caplog.text


async def test_logs_the_number_and_size_of_the_files_without_naming_them(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    device = phone(TEST_APP)
    device.files[TEST_APP] = write_split_set(tmp_path / "device")
    analyzer = android_analyzer(FakeAapt2Dumper())
    scratch = tmp_path / "scratch"
    scratch.mkdir()

    with caplog.at_level(logging.INFO):
        await map_installed_app(
            FakeDeviceDriver(device), analyzer, device.info.id, TEST_APP, scratch_root=scratch
        )

    line = next(r.getMessage() for r in caplog.records if r.name == map_target.__name__)
    assert line.startswith("pulled 6 files, ")
    assert "bombarda-pull-" in line
    assert ".apk" not in line
    assert str(scratch) not in line
