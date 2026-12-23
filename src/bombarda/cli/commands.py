# SPDX-License-Identifier: Apache-2.0
"""The commands `run`, `doctor` and `list`: each parses its options, composes, runs and renders."""

import contextlib
import os
import sys
from datetime import timedelta
from functools import partial
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from bombarda.application.list_targets import find_targets
from bombarda.application.run_session import BlindSession, installed_app, local_artifact
from bombarda.application.session.outcome import exit_code
from bombarda.application.session_device import session_device
from bombarda.application.target_selection import SelectionFailed, select_app
from bombarda.cli.compose import (
    DEFAULT_PLATFORMS,
    RunDependencies,
    compose,
    compose_doctor,
    compose_listing,
    doctor_inputs,
    user_config_path,
)
from bombarda.cli.flags import (
    MODEL_VARIABLE,
    PLATFORM,
    FlagError,
    RunFlags,
    check_config,
    validate_run_flags,
)
from bombarda.cli.interactive import TerminalChooser, is_interactive, terminal_lines
from bombarda.cli.log_setup import not_in_the_listing
from bombarda.cli.render import (
    render_listing,
    render_not_ready,
    render_report,
    render_run_summary,
    repeat_command,
    summarize,
    use_color,
)
from bombarda.cli.signals import StopSwitch, run_async
from bombarda.config import ConfigError, load_config
from bombarda.domain.artifact import AppArtifact
from bombarda.domain.errors import InvariantViolation, PortError
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import NavigationMode
from bombarda.domain.text import one_line

# Exit code of a tool or configuration error (ADR-0024).
_EXIT_ERROR = 2
_EXIT_INTERRUPTED = 130  # Ctrl+C (ADR-0024)

# Panels of `bombarda run --help`. Intensity and navigation are the two axes of ADR-0004.
_TARGET = "Target"
_INTENSITY = "Intensity: how hard the session pushes"
_NAVIGATION = "Navigation: how the app is explored"
_CONTEXT = "Context"
_BEHAVIOR = "Behavior"


# The help of `run`, given to Typer in place of a docstring. One line for each paragraph: Typer
# keeps the line breaks of the source, and the terminal wraps the lines (M3-13).
RUN_HELP = "\n\n".join(
    (
        "Start a test session (the default command).",
        "In a terminal, the app and the device that are not given are chosen from lists. With no "
        "device ready, an emulator is started for the session and stopped after it. Only --blind "
        "can run for now: navigation with a model comes later.",
        "Exit code: 0 with no findings, 1 with a crash or an ANR, 2 on an error, 3 when the run "
        "is inconclusive, and 128 plus the signal number when interrupted.",
    )
)


async def _run_session(
    dependencies: RunDependencies,
    flags: RunFlags,
    chooser: "TerminalChooser | None",
    switch: StopSwitch,
) -> int:
    """Take the device of the session, choose the app and run; the exit code of the outcome.

    With a `chooser`, the user picks what the flags leave open (ADR-0043). An emulator started
    for the session is stopped on release, also when no app is chosen (ADR-0038). `switch` gets
    the stop signals while the session runs (ADR-0058).
    """
    options = dependencies.options
    async with session_device(
        dependencies.driver, dependencies.launcher, options.device, chooser
    ) as chosen:
        origin = "started by Bombarda, which stops it" if chosen.owned else "already connected"
        typer.echo(f"Using:      {one_line(chosen.id.value)} ({origin})")
        package = options.package
        chose_app = False
        if chooser is not None and options.apk is None and package is None:
            package = await select_app(dependencies.driver, chosen.id, chooser)
            chose_app = True
            typer.echo(f"Target:     installed app {one_line(package.value)}")
        if chooser is not None and (chose_app or chooser.chose_device):
            print_repeat_command(
                flags,
                options.session.seed,
                device=None if chosen.owned else chosen.id,
                package=package,
            )
        driver, analyzer = dependencies.driver, dependencies.analyzer
        if options.apk is not None:
            artifact = AppArtifact(options.apk)
            prepare = local_artifact(driver, analyzer, chosen.id, artifact)
        else:
            # The flags ask for an app when there is no chooser to give one.
            assert package is not None
            prepare = installed_app(driver, analyzer, chosen.id, package)
        session = BlindSession(
            config=options.session,
            device=chosen.info,
            driver=driver,
            sentinel=dependencies.sentinel,
            prepare=prepare,
        )
        minutes = options.session.active_duration // timedelta(minutes=1)
        intensity = options.session.intensity.value
        typer.echo(f"Running a {intensity} session for {minutes} min: Ctrl+C stops it")
        with switch.bound(session.interrupt):
            result = await session.run()
        # Printed here: a signal ends the command when this work returns. The terminal may be
        # gone after SIGHUP, and the emulator still has to be stopped.
        with contextlib.suppress(OSError):
            typer.echo(render_run_summary(result.context, result.ended, result.outcome))
            if result.outcome.error is not None:
                typer.echo(one_line(f"Error: {result.outcome.error}"), err=True)
        return exit_code(result.outcome)


def print_repeat_command(
    flags: RunFlags, seed: Seed, *, device: DeviceId | None, package: PackageName | None
) -> None:
    """Print the line that runs the same session again, and what it leaves out (ADR-0043 f).

    No `device` means an emulator that was started for the session.
    """
    command = repeat_command(flags, seed=seed, device=device, package=package)
    typer.echo(f"Repeat with: {command}")
    if device is None:
        message = "-d is left out of that line: a started emulator gets a new serial"
        typer.echo(f"Note: {message}", err=True)
    if flags.api_base is not None:
        message = "--api-base is left out of that line, as it may hold credentials: add it again"
        typer.echo(f"Note: {message}", err=True)


def _fail(message: str) -> NoReturn:
    # Last line of defence: only "\n" ends a line, as in the multi-line message of an emulator
    # that did not start; whatever else cannot be printed is escaped, wherever the text came from.
    first, *rest = (one_line(line) for line in message.split("\n"))
    typer.echo("\n".join([f"Error: {first}", *rest]), err=True)
    raise typer.Exit(_EXIT_ERROR)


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
    ] = PLATFORM,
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
    """Start a test session; its help is `RUN_HELP`."""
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
    interactive = is_interactive(ci=flags.ci)
    try:
        # The file is read before the flags are validated, once `--config` is known to be one.
        if flags.config is not None:
            check_config(flags.config)
        config_path = user_config_path() if flags.config is None else flags.config
        file_config = load_config(config_path, explicit=flags.config is not None)
        options = validate_run_flags(
            flags,
            environment_model=os.environ.get(MODEL_VARIABLE),
            file_config=file_config,
            config_path=config_path,
            interactive=interactive,
        )
        if options.session.navigation is NavigationMode.LLM:
            # Refused before any device is taken or emulator started (ADR-0058).
            _fail("navigation with a model is not implemented yet (backlog M5): run with --blind")
        dependencies = compose(options)
    except (ConfigError, FlagError, InvariantViolation, PortError) as error:
        _fail(str(error))
    typer.echo(summarize(dependencies.options))
    chooser = TerminalChooser(terminal_lines) if interactive else None
    switch = StopSwitch()
    try:
        code = run_async(
            partial(_run_session, dependencies, flags, chooser, switch), on_stop=switch
        )
    except PortError as error:
        _fail(str(error))
    except SelectionFailed as error:
        _fail(one_line(str(error)))
    if code:
        raise typer.Exit(code)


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

    SIGINT, SIGTERM and SIGHUP stop the checks and the program one of them runs: exit 130, 143, 129.
    """
    try:
        if config is not None:
            check_config(config)
        use_case = compose_doctor(DEFAULT_PLATFORMS)
        state, choice = doctor_inputs(config)
        report = run_async(partial(use_case.run, state, choice, os.environ))
    except (FlagError, PortError) as error:
        _fail(str(error))
    except KeyboardInterrupt:
        raise typer.Exit(_EXIT_INTERRUPTED) from None
    color = use_color(terminal=sys.stdout.isatty(), environ=os.environ)
    typer.echo(render_report(report, color=color), color=color)
    if report.failed:
        raise typer.Exit(_EXIT_ERROR)


def list_command() -> None:
    """List the devices, with the third-party apps of the ready ones."""
    try:
        driver, diagnostics = compose_listing()
        targets = run_async(partial(find_targets, driver, diagnostics), not_in_the_listing)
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
