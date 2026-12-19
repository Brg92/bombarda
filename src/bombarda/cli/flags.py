# SPDX-License-Identifier: Apache-2.0
"""The flags of `run` and their validation (ADR-0032)."""

import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from bombarda.config import FileConfig, is_http_url, one_line, select_model
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import IntensityProfile, NavigationMode, SessionConfig

MODEL_VARIABLE = "BOMBARDA_MODEL"
PLATFORM = "android"
_APK_SUFFIXES = (".apk", ".apks")
_MAX_DURATION_MINUTES = 24 * 60


class FlagError(ValueError):
    """A `run` flag, or a combination of flags, is refused (ADR-0032)."""


@dataclass(frozen=True)
class RunFlags:
    """The flags of `run` as typed, before validation."""

    apk: Path | None = None
    package: str | None = None
    device: str | None = None
    platform: str = PLATFORM
    maxima: bool = False
    blind: bool = False
    duration: int | None = None
    seed: int | None = None
    model: str | None = None
    api_base: str | None = field(default=None, repr=False)  # may hold credentials
    config: Path | None = None
    mapping: Path | None = None
    source: Path | None = None
    save: bool = False
    out: Path | None = None
    polite: bool = False
    wipe: bool = False
    no_pin: bool = False
    ci: bool = False
    no_redact: bool = False


@dataclass(frozen=True)
class RunOptions:
    """The validated settings of one `run`.

    With neither `apk` nor `package`, the app is chosen interactively.
    """

    apk: Path | None
    package: PackageName | None
    device: DeviceId | None
    platform: str
    session: SessionConfig
    api_base: str | None = field(repr=False)  # may hold credentials
    config_file: Path | None
    mapping: Path | None
    source: Path | None
    save: bool
    out: Path | None
    polite: bool
    wipe: bool
    no_pin: bool
    ci: bool
    no_redact: bool
    virtual_device: str | None  # of the configuration file


def _draw_seed() -> int:
    return secrets.randbits(63)


def validate_run_flags(
    flags: RunFlags,
    *,
    environment_model: str | None = None,
    file_config: FileConfig | None = None,
    config_path: Path | None = None,
    draw_seed: Callable[[], int] = _draw_seed,
    interactive: bool = True,
) -> RunOptions:
    """Check the flags of `run` and turn them into the settings of a session (ADR-0032).

    `environment_model` is the value of BOMBARDA_MODEL, `file_config` what the configuration file
    at `config_path` sets (ADR-0034), and `draw_seed` provides the seed when none is given. The
    file is not read here. `interactive` says whether the app can be asked for (ADR-0043). Raise
    `FlagError` or `InvariantViolation` on the first input refused.
    """
    if flags.apk is not None and flags.package is not None:
        raise FlagError("--apk and --package cannot be used together")
    if flags.ci and flags.apk is None and flags.package is None:
        raise FlagError("--ci needs --apk or --package: the app cannot be chosen interactively")
    if not interactive and flags.apk is None and flags.package is None:
        raise FlagError(
            "no app given and this is not an interactive terminal: pass --package or --apk "
            "(see `bombarda list`)"
        )
    if flags.apk is not None:
        _check_apk(flags.apk)
    package = None if flags.package is None else PackageName(flags.package)
    device = None if flags.device is None else DeviceId(flags.device)
    if flags.platform != PLATFORM:
        raise FlagError(f"--platform {flags.platform!r} is not supported yet, only {PLATFORM}")

    intensity = IntensityProfile.MAXIMA if flags.maxima else IntensityProfile.LIGHT
    file_config = file_config or FileConfig()
    model, api_base = _llm_settings(flags, environment_model, file_config, config_path)
    session = SessionConfig(
        intensity=intensity,
        navigation=NavigationMode.BLIND if flags.blind else NavigationMode.LLM,
        active_duration=_active_duration(flags.duration, intensity),
        seed=Seed(draw_seed() if flags.seed is None else flags.seed),
        model=model,
    )
    if flags.api_base is not None:
        _check_api_base(flags.api_base)

    if flags.config is not None:
        check_config(flags.config)
    if flags.mapping is not None:
        _check_file("--mapping", flags.mapping)
    if flags.source is not None and not _is_directory(flags.source):
        raise FlagError(f"--source: no such directory: {str(flags.source)!r}")
    if flags.out is not None:
        if not flags.save:
            raise FlagError("--out has no effect without --save")
        _check_out(flags.out)

    return RunOptions(
        apk=flags.apk,
        package=package,
        device=device,
        platform=flags.platform,
        session=session,
        api_base=api_base,
        config_file=flags.config,
        mapping=flags.mapping,
        source=flags.source,
        save=flags.save,
        out=flags.out,
        polite=flags.polite,
        wipe=flags.wipe,
        no_pin=flags.no_pin,
        ci=flags.ci,
        no_redact=flags.no_redact,
        virtual_device=file_config.avd,
    )


def _check_apk(apk: Path) -> None:
    # The format is checked first, so that an unsupported one is named even if the path is wrong.
    suffix = apk.suffix.lower()
    if suffix not in _APK_SUFFIXES:
        raise FlagError(f"--apk accepts only .apk and .apks files, got {str(apk)!r}")
    _check_file("--apk", apk)


def check_config(config: Path) -> None:
    if not config.name.endswith(".toml"):
        raise FlagError(f"--config must be a .toml file, got {str(config)!r}")
    _check_file("--config", config)


def _check_file(flag: str, path: Path) -> None:
    try:
        found = path.is_file()
    except OSError:  # for example a name too long for the file system
        found = False
    if not found:
        raise FlagError(f"{flag}: no such file: {str(path)!r}")


def _is_directory(path: Path) -> bool:
    try:
        return path.is_dir()
    except OSError:
        return False


def _check_out(out: Path) -> None:
    try:
        in_the_way = out.exists() and not out.is_dir()
    except OSError as error:
        raise FlagError(f"--out cannot be used: {error.strerror}: {str(out)!r}") from error
    if in_the_way:
        raise FlagError(f"--out must be a directory, got the file {str(out)!r}")


def _active_duration(minutes: int | None, intensity: IntensityProfile) -> timedelta:
    if minutes is None:
        return intensity.default_duration
    if not 1 <= minutes <= _MAX_DURATION_MINUTES:
        raise FlagError(f"--duration is from 1 to {_MAX_DURATION_MINUTES} minutes, got {minutes}")
    return timedelta(minutes=minutes)


def _llm_settings(
    flags: RunFlags,
    environment_model: str | None,
    file_config: FileConfig,
    config_path: Path | None,
) -> tuple[str | None, str | None]:
    """The model and the API base of the session, and neither with `--blind` (ADR-0034).

    The model is `--model`, else BOMBARDA_MODEL, else the one of the configuration file. The API
    base of the file belongs to the model of the file: with another model only `--api-base`
    applies, so that no provider key is sent to an endpoint it was not paired with.
    """
    if flags.blind:
        # Only what was typed is refused: neither a variable nor the file must stop `--blind`.
        for flag, value in (("--model", flags.model), ("--api-base", flags.api_base)):
            if value is not None:
                raise FlagError(f"{flag} cannot be used with --blind, which makes no LLM calls")
        return None, None
    api_base = flags.api_base
    if flags.model is not None:
        model = flags.model
    else:
        model, paired_api_base, _ = select_model(environment_model, file_config)
        if api_base is None:
            api_base = paired_api_base
    if model is None or not model.strip():
        file = "the configuration file" if config_path is None else one_line(str(config_path))
        raise FlagError(
            f"LLM navigation needs a model: pass --model, set {MODEL_VARIABLE}, set llm.model "
            f"in {file}, or use --blind to test without an LLM; see `bombarda --help`"
        )
    return model, api_base


def _check_api_base(url: str) -> None:
    # No message repeats the URL: it may hold credentials.
    if not is_http_url(url):
        raise FlagError("--api-base must be an http or https URL with a host")
