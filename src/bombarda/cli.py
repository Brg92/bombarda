# SPDX-License-Identifier: Apache-2.0
"""Command line of Bombarda: `run`, which is the default, `doctor` and `list`.

It is also the composition root, the one place where the dependencies of a command are
assembled, from the flags (spec §4.B, ADR-0036).
"""

import asyncio
import codecs
import contextlib
import logging
import os
import secrets
import shlex
import signal
import sys
from collections.abc import Callable, Coroutine, Generator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from functools import partial
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, Any, NoReturn, Protocol, TextIO, TypeVar

import typer
from typer.core import TyperGroup

from bombarda.application.doctor import (
    ConfigState,
    DoctorCheckUseCase,
    DoctorReport,
    ModelChoice,
)
from bombarda.application.list_targets import DeviceListing, find_targets
from bombarda.application.session_device import session_device
from bombarda.application.target_selection import SelectionFailed, select_app
from bombarda.config import (
    ConfigError,
    FileConfig,
    default_config_path,
    is_http_url,
    load_config,
    one_line,
    select_model,
)
from bombarda.domain.device import DeviceInfo
from bombarda.domain.diagnostics import AdbDeviceState, CheckStatus
from bombarda.domain.errors import InvariantViolation, PortError
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.installed_app import InstalledApp
from bombarda.domain.ports import (
    DeviceDriver,
    EmulatorLauncher,
    HostDiagnostics,
    LlmEndpointProbe,
    PlatformFactory,
)
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import IntensityProfile, NavigationMode, SessionConfig
from bombarda.infrastructure.llm.probe import HttpEndpointProbe
from bombarda.infrastructure.platforms import NOT_READY_RECORD, PlatformSettings
from bombarda.infrastructure.platforms.android.factory import AndroidPlatformFactory

# Exit code of a tool or configuration error (ADR-0024). The commands that are not implemented
# yet use it too, so that a CI job never passes on one of them (ADR-0032).
_EXIT_ERROR = 2
_EXIT_INTERRUPTED = 130  # Ctrl+C (ADR-0024)

# The signals that end the work of a command, which then exits 128 plus their number (ADR-0024).
_STOP_SIGNALS = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)

_HELP_OPTIONS = ("-h", "--help")

_logger = logging.getLogger(__name__)

_Result = TypeVar("_Result")

_MODEL_VARIABLE = "BOMBARDA_MODEL"
_PLATFORM = "android"
_APK_SUFFIXES = (".apk", ".apks")
_READ_SIZE = 4096  # bytes, a whole line of a terminal
_MAX_DURATION_MINUTES = 24 * 60

# The factory of each platform that `--platform` can name: constructors, so that nothing is
# shared between two commands.
Platforms = Mapping[str, Callable[[PlatformSettings], PlatformFactory]]
DEFAULT_PLATFORMS: Platforms = MappingProxyType({_PLATFORM: AndroidPlatformFactory})

# Panels of `bombarda run --help`. Intensity and navigation are the two axes of ADR-0004.
_TARGET = "Target"
_INTENSITY = "Intensity: how hard the session pushes"
_NAVIGATION = "Navigation: how the app is explored"
_CONTEXT = "Context"
_BEHAVIOR = "Behavior"

# One line for each paragraph: Typer keeps the line breaks of the source.
_HELP = "\n\n".join(
    (
        "Crash testing for Android apps.",
        "A session has two independent axes. Intensity: light (default, 3 minutes) or maxima "
        "(--maxima, 30 minutes). Navigation: an LLM (default, set its model with --model, "
        "BOMBARDA_MODEL or the configuration file) or blind (--blind, no LLM calls). All four "
        "combinations are valid.",
        "bombarda followed by flags, or by nothing, is bombarda run. "
        "See bombarda run --help for every flag.",
    )
)


class FlagError(ValueError):
    """A `run` flag, or a combination of flags, is refused (ADR-0032)."""


@dataclass(frozen=True)
class RunFlags:
    """The flags of `run` as typed, before validation."""

    apk: Path | None = None
    package: str | None = None
    device: str | None = None
    platform: str = _PLATFORM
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
    if flags.platform != _PLATFORM:
        raise FlagError(f"--platform {flags.platform!r} is not supported yet, only {_PLATFORM}")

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
        _check_config(flags.config)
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


def _is_terminal(stream: TextIO | None) -> bool:
    """Whether a standard stream is a terminal; it may be missing or closed."""
    try:
        return stream is not None and stream.isatty()
    except ValueError:  # closed
        return False


def _is_interactive(*, ci: bool) -> bool:
    """Whether the user can be asked: only `--ci` and the two terminals decide (ADR-0043)."""
    return not ci and _is_terminal(sys.stdin) and _is_terminal(sys.stdout)


def _check_apk(apk: Path) -> None:
    # The format is checked first, so that an unsupported one is named even if the path is wrong.
    suffix = apk.suffix.lower()
    if suffix not in _APK_SUFFIXES:
        raise FlagError(f"--apk accepts only .apk and .apks files, got {str(apk)!r}")
    _check_file("--apk", apk)


def _check_config(config: Path) -> None:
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
            f"LLM navigation needs a model: pass --model, set {_MODEL_VARIABLE}, set llm.model "
            f"in {file}, or use --blind to test without an LLM; see `bombarda --help`"
        )
    return model, api_base


def _check_api_base(url: str) -> None:
    # No message repeats the URL: it may hold credentials.
    if not is_http_url(url):
        raise FlagError("--api-base must be an http or https URL with a host")


@dataclass(frozen=True)
class RunDependencies:
    """What a `run` is assembled from.

    It holds only what exists and has a consumer: the session context, the event bus, the LLM
    adapter and the reporter are added by the tasks that first use them.
    """

    options: RunOptions
    platform: PlatformFactory
    driver: DeviceDriver
    launcher: EmulatorLauncher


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
    )


def compose_listing(
    platforms: Platforms = DEFAULT_PLATFORMS,
) -> tuple[DeviceDriver, HostDiagnostics]:
    """Assemble what `list` needs from the only platform, with no device contact."""
    factory = platforms[_PLATFORM](PlatformSettings())
    return factory.device_driver(), factory.host_diagnostics()


def render_listing(listing: DeviceListing) -> str:
    """Describe a device and its apps, one on each line with the package name first.

    Nothing is wrapped or cut, and text from the device is escaped so that it stays on its line
    (ADR-0038).
    """
    lines = [_device_heading(listing.device)]
    if listing.error is None:
        lines += _app_lines(listing.apps)
    return "\n".join(lines)


def _device_heading(device: DeviceInfo) -> str:
    traits = (f"API {device.os_api_level}", device.kind.value, device.link.value)
    return one_line(f"{device.id.value}: {', '.join((device.model, *traits))}")


def render_not_ready(device: AdbDeviceState) -> str:
    """A device that cannot be used yet, its state and what to do, on one line."""
    return one_line(f"{device.serial}: not ready ({device.state_name}): {device.hint}")


def _app_lines(apps: Sequence[InstalledApp]) -> list[str]:
    if not apps:
        return ["  No third-party apps"]
    return [f"  {row}" for row in _app_rows(apps)]


def _app_rows(apps: Sequence[InstalledApp]) -> list[str]:
    """The package and the version of each app, in two columns."""
    width = max(len(app.package.value) for app in apps)
    return [f"{app.package.value:<{width}}  {_version(app)}" for app in apps]


def _version(app: InstalledApp) -> str:
    name = "-" if app.version_name is None else one_line(app.version_name)
    return name if app.version_code is None else f"{name} ({app.version_code})"


async def _use_session_device(
    dependencies: RunDependencies, flags: RunFlags, chooser: "TerminalChooser | None"
) -> None:
    """Take the device of the session, choose the app, and release the device.

    With a `chooser`, the user picks what the flags leave open (ADR-0043). An emulator started
    for the session is stopped on release, also when no app is chosen (ADR-0038). The session
    itself comes with M3-8.
    """
    options = dependencies.options
    async with session_device(
        dependencies.driver, dependencies.launcher, options.device, chooser
    ) as chosen:
        origin = "started by Bombarda, which stops it" if chosen.owned else "already connected"
        typer.echo(f"Using:      {one_line(chosen.id.value)} ({origin})")
        if chooser is None:
            return
        app = None
        if options.apk is None and options.package is None:
            app = await select_app(dependencies.driver, chosen.id, chooser)
            typer.echo(f"Target:     installed app {app.value}")
        if app is None and not chooser.chose_device:
            return
        command = repeat_command(
            flags,
            seed=options.session.seed,
            device=None if chosen.owned else chosen.id,
            package=options.package if app is None else app,
        )
        typer.echo(f"Repeat with: {command}")
        if chosen.owned:
            message = "-d is left out of that line: a started emulator gets a new serial"
            typer.echo(f"Note: {message}", err=True)
        if flags.api_base is not None:
            message = (
                "--api-base is left out of that line, as it may hold credentials: add it again"
            )
            typer.echo(f"Note: {message}", err=True)


def repeat_command(
    flags: RunFlags, *, seed: Seed, device: DeviceId | None, package: PackageName | None
) -> str:
    """The command line that runs the same session without a question (ADR-0043 f).

    It holds what was typed, what was chosen and the seed, and never `--api-base`, which may
    hold credentials.
    """
    arguments = ["bombarda"]
    values = (
        ("-d", None if device is None else device.value),
        ("-p", None if package is None else package.value),
        ("-a", flags.apk),
        ("--duration", flags.duration),
        ("--seed", seed.value),
        ("--model", flags.model),
        ("--config", flags.config),
        ("--mapping", flags.mapping),
        ("--source", flags.source),
        ("--out", flags.out),
    )
    for name, value in values:
        if value is not None:
            arguments += [name, str(value)]
    switches = (
        ("--maxima", flags.maxima),
        ("--blind", flags.blind),
        ("--save", flags.save),
        ("--polite", flags.polite),
        ("--wipe", flags.wipe),
        ("--no-pin", flags.no_pin),
        ("--no-redact", flags.no_redact),
    )
    arguments += [name for name, typed in switches if typed]
    # A path that is not valid UTF-8 cannot be printed as it is, as in the summary.
    return one_line(shlex.join(arguments)).encode(errors="backslashreplace").decode()


def summarize(options: RunOptions) -> str:
    """Describe the session that the options resolve to, one setting on each line."""
    if options.apk is not None:
        target = f"APK file {options.apk}"
    elif options.package is not None:
        target = f"installed app {options.package.value}"
    else:
        target = "chosen interactively"
    session = options.session
    navigation = (
        "blind, no LLM calls"
        if session.navigation is NavigationMode.BLIND
        else f"LLM, model {session.model}"
    )
    minutes = session.active_duration // timedelta(minutes=1)
    summary = "\n".join(
        (
            f"Target:     {target}",
            f"Device:     {options.device.value if options.device else 'detected automatically'}",
            f"Intensity:  {session.intensity.value}",
            f"Navigation: {navigation}",
            f"Duration:   {minutes} min of active time",
            f"Seed:       {session.seed.value}",
        )
    )
    # A path or an argument that is not valid UTF-8 cannot be printed as it is.
    return summary.encode(errors="backslashreplace").decode()


class _RunByDefault(TyperGroup):
    """Reads `bombarda`, alone or followed by flags, as `bombarda run`."""

    # The context is typed `Any` because Typer exposes its class only in a private module.
    def parse_args(self, ctx: Any, args: list[str]) -> list[str]:
        if not args or (args[0].startswith("-") and args[0] not in _HELP_OPTIONS):
            args = ["run", *args]
        return super().parse_args(ctx, args)


app = typer.Typer(
    cls=_RunByDefault,
    help=_HELP,
    add_completion=False,
    context_settings={"help_option_names": list(_HELP_OPTIONS)},
    # Local variables in a traceback could hold API keys or credentials.
    pretty_exceptions_show_locals=False,
)


class _OneLineFormatter(logging.Formatter):
    """One line for each record, without a traceback."""

    def format(self, record: logging.LogRecord) -> str:
        message = one_line(record.getMessage())
        if record.levelno >= logging.ERROR:
            return f"Error: {message}"
        if record.levelno >= logging.WARNING:
            return f"Warning: {message}"
        return message


_LogFilter = Callable[[logging.LogRecord], bool]


def _not_in_the_listing(record: logging.LogRecord) -> bool:
    """Whether `list` has to show a record: a device that is not ready is in its answer."""
    return not hasattr(record, NOT_READY_RECORD)


@contextlib.contextmanager
def _logging_to_stderr(shown: _LogFilter | None = None) -> Generator[None]:
    """Show on stderr the warnings of anyone and what Bombarda reports (ADR-0038).

    With `shown`, only the records it accepts.
    """
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(_OneLineFormatter())
    if shown is not None:
        handler.addFilter(shown)
    root, project = logging.getLogger(), logging.getLogger("bombarda")
    level = project.level
    root.addHandler(handler)
    project.setLevel(logging.INFO)
    try:
        yield
    finally:
        project.setLevel(level)
        root.removeHandler(handler)


class LineReader:
    """Reads the lines typed at a terminal without blocking the event loop (ADR-0043 d).

    A stop signal cancels the wait at once, which `input` would not let it do. What follows a
    line is kept for the next one. The settings of the terminal are not changed.
    """

    def __init__(self, descriptor: int) -> None:
        self._descriptor = descriptor
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._pending = ""

    async def read_line(self) -> str | None:
        """The next line without its end, or `None` at the end of the input."""
        while "\n" not in self._pending:
            await _readable(self._descriptor)
            try:
                typed = os.read(self._descriptor, _READ_SIZE)
            except BlockingIOError:
                continue
            except OSError:  # a terminal that is gone
                typed = b""
            if not typed:
                self._decoder.reset()
                self._pending = ""
                return None
            self._pending += self._decoder.decode(typed)
        line, _, self._pending = self._pending.partition("\n")
        return line


async def _readable(descriptor: int) -> None:
    """Wait until `descriptor` has something to read, or has reached its end."""
    loop = asyncio.get_running_loop()
    ready: asyncio.Future[None] = loop.create_future()

    def wake() -> None:
        if not ready.done():
            ready.set_result(None)

    loop.add_reader(descriptor, wake)
    try:
        await ready
    finally:
        loop.remove_reader(descriptor)


class Lines(Protocol):
    """Where the answers of the user come from."""

    async def read_line(self) -> str | None:
        """The next line without its end, or `None` when there is none."""
        ...


def _terminal_lines() -> Lines:
    return LineReader(sys.stdin.fileno())


class TerminalChooser:
    """Asks for the device and the app with numbered lines on standard output (ADR-0043 e).

    `open_lines` is called at the first question, so that a run that asks nothing reads nothing.
    """

    def __init__(self, open_lines: Callable[[], Lines]) -> None:
        self._open_lines = open_lines
        self._lines: Lines | None = None
        self.chose_device = False

    async def choose_device(self, devices: Sequence[DeviceInfo]) -> DeviceId:
        for number, device in enumerate(devices, start=1):
            typer.echo(f"{number}) {_device_heading(device)}")
        typer.echo(
            "Not listed? `bombarda list` and `bombarda doctor` say why a device is not ready."
        )
        while True:
            answer = await self._ask(f"Device [1-{len(devices)}]: ")
            number = _number_up_to(answer, len(devices))
            if number is not None:
                self.chose_device = True
                return devices[number - 1].id
            typer.echo(f"Type a number from 1 to {len(devices)}.")

    async def choose_app(self, device: DeviceId, apps: Sequence[InstalledApp]) -> PackageName:
        count = len(apps)
        digits = len(str(count))
        rows = [f"{number:>{digits}}) {row}" for number, row in enumerate(_app_rows(apps), start=1)]
        typer.echo(
            f"{_plural(count, 'third-party app')} on {one_line(device.value)}: "
            "type part of a package name to filter."
        )
        typer.echo("\n".join(rows))
        while True:
            answer = await self._ask(f"App [1-{count}]: ")
            if not answer or (answer.isascii() and answer.isdigit()):
                number = _number_up_to(answer, count)
                if number is not None:
                    return apps[number - 1].package
                typer.echo(f"Type a number from 1 to {count}, or part of a package name.")
                continue
            found = _matching(apps, answer)
            if len(found) == 1:
                return apps[found[0]].package
            if found:
                typer.echo("\n".join(rows[index] for index in found))
            else:
                typer.echo(one_line(f"No package name contains {answer!r}."))

    async def _ask(self, prompt: str) -> str:
        if self._lines is None:
            self._lines = self._open_lines()
        typer.echo(prompt, nl=False)
        try:
            line = await self._lines.read_line()
        except asyncio.CancelledError:
            _end_the_line()
            raise
        if line is None:
            _end_the_line()
            raise SelectionFailed("no choice made: the input ended")
        return line.strip()


def _end_the_line() -> None:
    """Leave the line of a prompt that got no answer; the terminal may be gone."""
    with contextlib.suppress(OSError):
        typer.echo()


def _number_up_to(answer: str, highest: int) -> int | None:
    """The number from 1 to `highest` that `answer` is, if it is one."""
    if not (answer.isascii() and answer.isdigit()):
        return None
    number = int(answer)
    return number if 1 <= number <= highest else None


def _matching(apps: Sequence[InstalledApp], text: str) -> list[int]:
    """Where the apps that `text` names are: the exact package, or all that contain it."""
    for index, app in enumerate(apps):
        if app.package.value == text:
            return [index]
    wanted = text.casefold()
    return [index for index, app in enumerate(apps) if wanted in app.package.value.casefold()]


async def _cancel_on_signal(
    work: Callable[[], Coroutine[Any, Any, _Result]], received: list[int]
) -> _Result:
    """Run `work` and cancel it on the first stop signal, which is added to `received`.

    Later ones do nothing, so that the teardown of the work can end (ADR-0038).
    """
    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    assert task is not None

    def stop(number: int) -> None:
        if not received:
            received.append(number)
            task.cancel()

    # A signal ignored from the start stays ignored, so that `nohup` keeps working.
    handled = [number for number in _STOP_SIGNALS if signal.getsignal(number) != signal.SIG_IGN]
    for number in handled:
        loop.add_signal_handler(number, stop, number)
    try:
        return await work()
    finally:
        for number in handled:
            loop.remove_signal_handler(number)


def _run_async(
    work: Callable[[], Coroutine[Any, Any, _Result]], shown: _LogFilter | None = None
) -> _Result:
    """Run the asynchronous work of a command, with its logging (ADR-0038).

    A stop signal cancels the work, whose teardown runs, and the command exits 128 plus the
    number of the signal: the signal wins over an error and over the result (ADR-0024).
    """
    received: list[int] = []
    with _logging_to_stderr(shown):
        try:
            result = asyncio.run(_cancel_on_signal(work, received))
        except (asyncio.CancelledError, Exception) as error:
            if not received:
                raise
            if not isinstance(error, asyncio.CancelledError):
                _logger.error("%s", error)
        else:
            if not received:
                return result
    # After SIGHUP the terminal may be gone.
    with contextlib.suppress(OSError):
        typer.echo(f"Interrupted by {signal.Signals(received[0]).name}", err=True)
    for stream in (sys.stdout, sys.stderr):
        _discard_if_gone(stream)
    raise typer.Exit(128 + received[0])


def _discard_if_gone(stream: TextIO) -> None:
    """Send what a stream still holds to the null device when it cannot be written.

    When its last flush fails, Python exits 120 instead of the status of the command.
    """
    try:
        stream.flush()
    except OSError:
        with contextlib.suppress(OSError), Path(os.devnull).open("wb") as null:
            os.dup2(null.fileno(), stream.fileno())


def _default_config_path() -> Path:
    try:
        home = Path.home()
    except RuntimeError:  # neither HOME nor an entry for the user
        home = Path("/")
    return default_config_path(os.environ, home)


def _fail(message: str) -> NoReturn:
    typer.echo(f"Error: {message}", err=True)
    raise typer.Exit(_EXIT_ERROR)


def _not_implemented(command: str, backlog: str) -> NoReturn:
    _fail(f"`bombarda {command}` is not implemented yet (backlog {backlog}).")


@app.command()
def run(
    apk: Annotated[
        Path | None,
        typer.Option(
            "--apk",
            "-a",
            help="Local .apk or .apks file to install and test. Not with --package.",
            rich_help_panel=_TARGET,
        ),
    ] = None,
    package: Annotated[
        str | None,
        typer.Option(
            "--package",
            "-p",
            help=(
                "Package name of an app already on the device. Not with --apk. Without both, "
                "chosen from a list in a terminal."
            ),
            rich_help_panel=_TARGET,
        ),
    ] = None,
    device: Annotated[
        str | None,
        typer.Option(
            "--device",
            "-d",
            help=(
                "Serial of the target device or emulator. When several are ready and it is "
                "not given, chosen from a list in a terminal, and an error elsewhere."
            ),
            rich_help_panel=_TARGET,
        ),
    ] = None,
    platform: Annotated[
        str,
        typer.Option(
            "--platform",
            help="Target platform. Only android is supported.",
            rich_help_panel=_TARGET,
        ),
    ] = _PLATFORM,
    maxima: Annotated[
        bool,
        typer.Option(
            "--maxima",
            "-m",
            help="Intensity maxima instead of light: 30 minutes and every chaos vector.",
            rich_help_panel=_INTENSITY,
        ),
    ] = False,
    duration: Annotated[
        int | None,
        typer.Option(
            "--duration",
            "-t",
            help="Minutes of active time, 1 to 1440. Default: 3 (light) or 30 (maxima).",
            rich_help_panel=_INTENSITY,
        ),
    ] = None,
    seed: Annotated[
        int | None,
        typer.Option(
            "--seed",
            help="Random seed, 0 to 2**63 - 1. Drawn at random when omitted.",
            rich_help_panel=_INTENSITY,
        ),
    ] = None,
    blind: Annotated[
        bool,
        typer.Option(
            "--blind",
            "-b",
            help="No LLM calls, instead of LLM navigation. Combines with --maxima.",
            rich_help_panel=_NAVIGATION,
        ),
    ] = False,
    model: Annotated[
        str | None,
        typer.Option(
            "--model",
            help=(
                "LLM model in LiteLLM format. Default: BOMBARDA_MODEL, then llm.model in the "
                "configuration file. Not with --blind."
            ),
            rich_help_panel=_NAVIGATION,
        ),
    ] = None,
    api_base: Annotated[
        str | None,
        typer.Option(
            "--api-base",
            help=(
                "Custom endpoint of the model, an http or https URL. Default: llm.api_base of "
                "the configuration file, only with the model of the file. Not with --blind."
            ),
            rich_help_panel=_NAVIGATION,
        ),
    ] = None,
    config: Annotated[
        Path | None,
        typer.Option(
            "--config",
            "-c",
            help=(
                "TOML configuration file. Default: ~/.config/bombarda/config.toml, or under "
                "XDG_CONFIG_HOME when set."
            ),
            rich_help_panel=_CONTEXT,
        ),
    ] = None,
    mapping: Annotated[
        Path | None,
        typer.Option(
            "--mapping",
            help="R8/ProGuard mapping.txt to deobfuscate stack traces.",
            rich_help_panel=_CONTEXT,
        ),
    ] = None,
    source: Annotated[
        Path | None,
        typer.Option(
            "--source",
            help="Source code folder to link crashes to lines of code.",
            rich_help_panel=_CONTEXT,
        ),
    ] = None,
    save: Annotated[
        bool,
        typer.Option(
            "--save",
            "-s",
            help="Save the report, screenshots and logs to disk.",
            rich_help_panel=_BEHAVIOR,
        ),
    ] = False,
    out: Annotated[
        Path | None,
        typer.Option(
            "--out",
            "-o",
            help="Folder for the saved files. Needs --save.",
            rich_help_panel=_BEHAVIOR,
        ),
    ] = None,
    polite: Annotated[
        bool,
        typer.Option(
            "--polite",
            help="Pace outgoing network traffic, on a best-effort basis.",
            rich_help_panel=_BEHAVIOR,
        ),
    ] = False,
    wipe: Annotated[
        bool,
        typer.Option(
            "--wipe",
            help="Clear the app data after every severe crash.",
            rich_help_panel=_BEHAVIOR,
        ),
    ] = False,
    no_pin: Annotated[
        bool,
        typer.Option(
            "--no-pin",
            help="Do not pin the app to the screen.",
            rich_help_panel=_BEHAVIOR,
        ),
    ] = False,
    ci: Annotated[
        bool,
        typer.Option(
            "--ci",
            help="Non-interactive mode for CI. Needs --apk or --package.",
            rich_help_panel=_BEHAVIOR,
        ),
    ] = False,
    no_redact: Annotated[
        bool,
        typer.Option(
            "--no-redact",
            help="Do not redact personal data in what a cloud LLM receives.",
            rich_help_panel=_BEHAVIOR,
        ),
    ] = False,
) -> None:
    """Start a test session (the default command).

    In a terminal, the app and the device that are not given are chosen from lists. For now the
    flags are checked, the session printed and its device taken, starting an emulator when none
    is ready: running the session is not implemented yet.
    """
    flags = RunFlags(
        apk=apk,
        package=package,
        device=device,
        platform=platform,
        maxima=maxima,
        blind=blind,
        duration=duration,
        seed=seed,
        model=model,
        api_base=api_base,
        config=config,
        mapping=mapping,
        source=source,
        save=save,
        out=out,
        polite=polite,
        wipe=wipe,
        no_pin=no_pin,
        ci=ci,
        no_redact=no_redact,
    )
    interactive = _is_interactive(ci=flags.ci)
    try:
        # The file is read before the flags are validated, once `--config` is known to be one.
        if flags.config is not None:
            _check_config(flags.config)
        config_path = _default_config_path() if flags.config is None else flags.config
        file_config = load_config(config_path, explicit=flags.config is not None)
        options = validate_run_flags(
            flags,
            environment_model=os.environ.get(_MODEL_VARIABLE),
            file_config=file_config,
            config_path=config_path,
            interactive=interactive,
        )
        dependencies = compose(options)
    except (ConfigError, FlagError, InvariantViolation, PortError) as error:
        _fail(str(error))
    typer.echo(summarize(dependencies.options))
    chooser = TerminalChooser(_terminal_lines) if interactive else None
    try:
        _run_async(partial(_use_session_device, dependencies, flags, chooser))
    except PortError as error:
        _fail(str(error))
    except SelectionFailed as error:
        _fail(one_line(str(error)))
    _not_implemented("run", "M3-8")


_STATUS_COLORS = {
    CheckStatus.OK: typer.colors.GREEN,
    CheckStatus.WARNING: typer.colors.YELLOW,
    CheckStatus.ERROR: typer.colors.RED,
}
_STATUS_WIDTH = 7
_NAME_WIDTH = 10
_ADVICE_INDENT = " " * (_STATUS_WIDTH + _NAME_WIDTH + 4)


def compose_doctor(platforms: Platforms, models: LlmEndpointProbe) -> DoctorCheckUseCase:
    """Assemble what `doctor` runs, without looking at anything yet."""
    factory = platforms[_PLATFORM](PlatformSettings())
    return DoctorCheckUseCase(factory.host_diagnostics(), models)


def render_report(report: DoctorReport, *, color: bool) -> str:
    """One line for each check, the fix under it when there is one, and the count."""
    lines: list[str] = []
    for result in report.results:
        status = f"{result.status.value:<{_STATUS_WIDTH}}"
        if color:
            status = typer.style(status, fg=_STATUS_COLORS[result.status])
        # What programs and devices say can hold anything: it is escaped to stay on its line.
        lines.append(f"{status}  {result.name:<{_NAME_WIDTH}}  {one_line(result.detail)}")
        if result.advice:
            lines.append(f"{_ADVICE_INDENT}{one_line(result.advice)}")
    errors, warnings = report.count(CheckStatus.ERROR), report.count(CheckStatus.WARNING)
    lines.append(f"{_plural(errors, 'error')}, {_plural(warnings, 'warning')}")
    return "\n".join(lines)


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def _use_color(*, terminal: bool, environ: Mapping[str, str]) -> bool:
    """Colour is for a terminal, and `NO_COLOR` turns it off (https://no-color.org)."""
    return terminal and not environ.get("NO_COLOR")


def _doctor_inputs(config: Path | None) -> tuple[ConfigState, ModelChoice]:
    """What the configuration file and the environment give a session without `--model`."""
    path = _default_config_path() if config is None else config
    error = ""
    try:
        file_config = load_config(path, explicit=config is not None)
    except ConfigError as refused:
        file_config, error = FileConfig(), str(refused)
    try:
        found = path.is_file()
    except OSError:
        found = False
    choice = ModelChoice(*select_model(os.environ.get(_MODEL_VARIABLE), file_config))
    return ConfigState(one_line(str(path)), found, error), choice


@app.command()
def doctor(
    config: Annotated[
        Path | None,
        typer.Option(
            "--config",
            "-c",
            help="TOML configuration file to check. Default: the one `run` reads.",
        ),
    ] = None,
) -> None:
    """Check the tools, devices and LLM setup Bombarda needs. Nothing is changed.

    Exits 2 when a check is an error, else 0, warnings included.
    """
    try:
        if config is not None:
            _check_config(config)
        use_case = compose_doctor(DEFAULT_PLATFORMS, HttpEndpointProbe())
        state, choice = _doctor_inputs(config)
        report = asyncio.run(use_case.run(state, choice, os.environ))
    except (FlagError, PortError) as error:
        _fail(str(error))
    except KeyboardInterrupt:
        raise typer.Exit(_EXIT_INTERRUPTED) from None
    color = _use_color(terminal=sys.stdout.isatty(), environ=os.environ)
    typer.echo(render_report(report, color=color), color=color)
    if report.failed:
        raise typer.Exit(_EXIT_ERROR)


@app.command("list")
def list_command() -> None:
    """List the devices, with the third-party apps of the ready ones."""
    try:
        driver, diagnostics = compose_listing()
        targets = _run_async(partial(find_targets, driver, diagnostics), _not_in_the_listing)
    except PortError as error:
        _fail(str(error))
    if not targets.ready:
        typer.echo(
            "No device is ready. Connect one, or start a session with `bombarda run`, "
            "which starts an emulator."
        )
    for position, listing in enumerate(targets.ready):
        if position:
            typer.echo()
        typer.echo(render_listing(listing))
        if listing.error is not None:
            typer.echo(one_line(f"Error: {listing.device.id.value}: {listing.error}"), err=True)
    if targets.not_ready:
        typer.echo()
        for device in targets.not_ready:
            typer.echo(render_not_ready(device))
    if targets.error is not None:
        message = f"Warning: the devices that are not ready cannot be listed: {targets.error}"
        typer.echo(one_line(message), err=True)
    if any(listing.error is not None for listing in targets.ready):
        raise typer.Exit(_EXIT_ERROR)
