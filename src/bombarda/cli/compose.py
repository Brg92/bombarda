# SPDX-License-Identifier: Apache-2.0
"""The composition root of the command line (ADR-0045).

The one place where the dependencies of a command are assembled, from the flags (spec §4.B,
ADR-0036).
"""

import contextlib
import os
import stat
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from bombarda.application.doctor import ConfigState, DoctorCheckUseCase, ModelChoice
from bombarda.cli.flags import MODEL_VARIABLE, PLATFORM, FlagError, RunOptions
from bombarda.config import (
    ConfigError,
    FileConfig,
    default_config_path,
    load_config,
    select_model,
)
from bombarda.domain.ports import (
    CrashSentinel,
    DeviceDriver,
    EmulatorLauncher,
    HostDiagnostics,
    LlmEndpointProbe,
    PlatformFactory,
    StaticAnalyzer,
)
from bombarda.domain.text import one_line
from bombarda.infrastructure.llm.probe import HttpEndpointProbe
from bombarda.infrastructure.platforms import PlatformSettings
from bombarda.infrastructure.platforms.android.factory import AndroidPlatformFactory

# The factory of each platform that `--platform` can name: constructors, so that nothing is
# shared between two commands.
Platforms = Mapping[str, Callable[[PlatformSettings], PlatformFactory]]
DEFAULT_PLATFORMS: Platforms = MappingProxyType({PLATFORM: AndroidPlatformFactory})


@dataclass(frozen=True)
class RunDependencies:
    """What a `run` is assembled from.

    It holds only what exists and has a consumer: the LLM adapter and the reporter are added by
    the tasks that first use them.
    """

    options: RunOptions
    platform: PlatformFactory
    driver: DeviceDriver
    launcher: EmulatorLauncher
    analyzer: StaticAnalyzer
    sentinel: CrashSentinel


def compose(options: RunOptions, platforms: Platforms = DEFAULT_PLATFORMS) -> RunDependencies:
    """Assemble the dependencies of a `run`, without contacting any device (ADR-0036).

    Raise `FlagError` for a platform with no factory in `platforms`, and `PortError` when an
    adapter cannot be made.
    """
    make_factory = platforms.get(options.platform)
    if make_factory is None:
        raise FlagError(f"--platform {options.platform!r} is not supported yet")
    factory = make_factory(PlatformSettings(virtual_device=options.virtual_device))
    return RunDependencies(
        options=options,
        platform=factory,
        driver=factory.device_driver(),
        launcher=factory.emulator_launcher(),
        analyzer=factory.static_analyzer(),
        sentinel=factory.crash_sentinel(),
    )


def compose_listing(
    platforms: Platforms = DEFAULT_PLATFORMS,
) -> tuple[DeviceDriver, HostDiagnostics]:
    """Assemble what `list` needs from the only platform, with no device contact."""
    factory = platforms[PLATFORM](PlatformSettings())
    return factory.device_driver(), factory.host_diagnostics()


def user_config_path() -> Path:
    try:
        home = Path.home()
    except RuntimeError:  # neither HOME nor an entry for the user
        home = Path("/")
    return default_config_path(os.environ, home)


def compose_doctor(
    platforms: Platforms = DEFAULT_PLATFORMS, models: LlmEndpointProbe | None = None
) -> DoctorCheckUseCase:
    """Assemble what `doctor` runs, without looking at anything yet."""
    factory = platforms[PLATFORM](PlatformSettings())
    return DoctorCheckUseCase(factory.host_diagnostics(), models or HttpEndpointProbe())


def doctor_inputs(config: Path | None) -> tuple[ConfigState, ModelChoice]:
    """What the configuration file and the environment give a session without `--model`."""
    path = user_config_path() if config is None else config
    error = ""
    try:
        file_config = load_config(path, explicit=config is not None)
    except ConfigError as refused:
        file_config, error = FileConfig(), str(refused)
    try:
        found = path.is_file()
    except OSError:
        found = False
    mode = None
    if found:
        with contextlib.suppress(OSError):  # gone since, or not ours to look at
            mode = stat.S_IMODE(path.stat().st_mode)
    choice = ModelChoice(*select_model(os.environ.get(MODEL_VARIABLE), file_config))
    return ConfigState(one_line(str(path)), found, error, mode), choice
