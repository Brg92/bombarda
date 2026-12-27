# SPDX-License-Identifier: Apache-2.0
"""The flags of `run`: their validation (ADR-0032) and the two ways to reach it."""

import os
import re
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner, Result

from bombarda.cli import app, commands
from bombarda.cli.flags import FlagError, RunFlags, RunOptions, validate_run_flags
from bombarda.cli.render import summarize
from bombarda.config import FileConfig
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import IntensityProfile, NavigationMode
from tests.fakes.cli import use_platform, use_sessions, use_terminal
from tests.fakes.platform import FakePlatformFactory

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_RUNNER = CliRunner(env={"COLUMNS": "200", "NO_COLOR": "1", "BOMBARDA_MODEL": None})

_ENTRY_PATHS = pytest.mark.parametrize("entry", [[], ["run"]], ids=["bare", "run"])


@pytest.fixture(autouse=True)
def fake_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    """No device is connected, and the emulator is a fake one."""
    use_platform(monkeypatch, lambda _: FakePlatformFactory())
    use_sessions(monkeypatch)


@pytest.fixture(autouse=True)
def terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run the commands as from a terminal, which the runner is not."""
    use_terminal(monkeypatch)


def _invoke(*args: str, model_variable: str | None = None) -> Result:
    return _RUNNER.invoke(app, list(args), env={"BOMBARDA_MODEL": model_variable})


def _plain(text: str) -> str:
    return " ".join(_ANSI.sub("", text).split())


def _file(directory: Path, name: str) -> Path:
    path = directory / name
    path.write_bytes(b"")
    return path


def _blind(**flags: Any) -> RunOptions:
    return validate_run_flags(replace(RunFlags(blind=True), **flags))


def _refused(flags: RunFlags, message: str, environment_model: str | None = "ollama/x") -> None:
    with pytest.raises((FlagError, InvariantViolation), match=re.escape(message)):
        validate_run_flags(flags, environment_model=environment_model)


@pytest.fixture
def resolved(monkeypatch: pytest.MonkeyPatch) -> list[RunOptions]:
    """The options each command line resolves to, caught as they are validated."""
    caught: list[RunOptions] = []
    validate = commands.validate_run_flags

    def catch(*args: Any, **kwargs: Any) -> RunOptions:
        caught.append(validate(*args, **kwargs))
        return caught[-1]

    monkeypatch.setattr(commands, "validate_run_flags", catch)
    return caught


# --- Defaults ----------------------------------------------------------------------------------


def test_defaults() -> None:
    options = validate_run_flags(
        RunFlags(), environment_model="ollama/llama3.1", draw_seed=lambda: 7
    )

    assert options.apk is None
    assert options.package is None
    assert options.device is None
    assert options.platform == "android"
    assert options.session.intensity is IntensityProfile.LIGHT
    assert options.session.navigation is NavigationMode.LLM
    assert options.session.active_duration == timedelta(minutes=3)
    assert options.session.seed == Seed(7)
    assert options.session.model == "ollama/llama3.1"
    assert (options.config_file, options.mapping, options.source, options.out) == (None,) * 4
    assert not any((options.save, options.polite, options.wipe, options.no_pin, options.ci))
    assert not options.no_redact


# --- The two axes ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("maxima", "blind", "intensity", "navigation", "minutes"),
    [
        (False, False, IntensityProfile.LIGHT, NavigationMode.LLM, 3),
        (False, True, IntensityProfile.LIGHT, NavigationMode.BLIND, 3),
        (True, False, IntensityProfile.MAXIMA, NavigationMode.LLM, 30),
        (True, True, IntensityProfile.MAXIMA, NavigationMode.BLIND, 30),
    ],
)
def test_intensity_and_navigation_combine_freely(
    maxima: bool,
    blind: bool,
    intensity: IntensityProfile,
    navigation: NavigationMode,
    minutes: int,
) -> None:
    flags = RunFlags(maxima=maxima, blind=blind, model=None if blind else "ollama/x")

    session = validate_run_flags(flags).session

    assert session.intensity is intensity
    assert session.navigation is navigation
    assert session.active_duration == timedelta(minutes=minutes)


# --- Target ------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["app.apk", "app.apks", "APP.APK"])
def test_supported_package_files(tmp_path: Path, name: str) -> None:
    apk = _file(tmp_path, name)

    assert _blind(apk=apk).apk == apk


@pytest.mark.parametrize("name", ["app.xapk", "app.apkm", "app.zip", "app"])
def test_other_formats_are_refused_by_name(tmp_path: Path, name: str) -> None:
    apk = _file(tmp_path, name)

    _refused(RunFlags(apk=apk), f"--apk accepts only .apk and .apks files, got {str(apk)!r}")


@pytest.mark.parametrize("name", ["missing.apk", "folder.apk", "x" * 300 + ".apk"])
def test_apk_must_be_an_existing_file(tmp_path: Path, name: str) -> None:
    (tmp_path / "folder.apk").mkdir()

    _refused(RunFlags(apk=tmp_path / name), "--apk: no such file")


def test_apk_and_package_exclude_each_other(tmp_path: Path) -> None:
    flags = RunFlags(apk=_file(tmp_path, "app.apk"), package="com.example.app")

    _refused(flags, "--apk and --package cannot be used together")


def test_package_and_device_become_value_objects() -> None:
    options = _blind(package="com.example.app", device="emulator-5554")

    assert options.package == PackageName("com.example.app")
    assert options.device == DeviceId("emulator-5554")


def test_an_invalid_package_name_is_refused() -> None:
    _refused(RunFlags(package="app"), "invalid package name: 'app'")


@pytest.mark.parametrize("device", ["", "two words"])
def test_an_invalid_device_id_is_refused(device: str) -> None:
    _refused(RunFlags(device=device), "a device id is non-empty, printable and has no whitespace")


@pytest.mark.parametrize("platform", ["ios", "Android", ""])
def test_only_android_is_supported(platform: str) -> None:
    _refused(RunFlags(platform=platform), "is not supported yet, only android")


def test_ci_cannot_choose_the_app_interactively() -> None:
    _refused(RunFlags(ci=True), "--ci needs --apk or --package")


def test_ci_accepts_either_target(tmp_path: Path) -> None:
    assert _blind(ci=True, package="com.example.app").ci
    assert _blind(ci=True, apk=_file(tmp_path, "app.apk")).ci


# --- Duration and seed -------------------------------------------------------------------------


@pytest.mark.parametrize("minutes", [1, 10, 1440])
def test_duration_is_taken_in_minutes(minutes: int) -> None:
    assert _blind(duration=minutes).session.active_duration == timedelta(minutes=minutes)


@pytest.mark.parametrize("minutes", [-5, 0, 1441, 10**30])
def test_duration_out_of_range_is_refused(minutes: int) -> None:
    _refused(RunFlags(duration=minutes), f"--duration is from 1 to 1440 minutes, got {minutes}")


@pytest.mark.parametrize("seed", [0, 2**63 - 1])
def test_a_given_seed_is_kept(seed: int) -> None:
    assert _blind(seed=seed).session.seed == Seed(seed)


@pytest.mark.parametrize("seed", [-1, 2**63])
def test_a_seed_out_of_range_is_refused(seed: int) -> None:
    _refused(RunFlags(seed=seed), "a seed is in the range [0, 2**63)")


def test_a_missing_seed_is_drawn_at_random() -> None:
    seeds = {_blind().session.seed.value for _ in range(8)}

    assert len(seeds) > 1
    assert all(0 <= seed < 2**63 for seed in seeds)


# --- Model and endpoint ------------------------------------------------------------------------


def test_the_flag_takes_precedence_over_the_variable() -> None:
    options = validate_run_flags(RunFlags(model="gemini/flash"), environment_model="ollama/x")

    assert options.session.model == "gemini/flash"


@pytest.mark.parametrize(
    ("flag", "variable"),
    [(None, None), (None, ""), (None, "  "), ("", None), (" ", "ollama/x")],
)
def test_llm_navigation_needs_a_model(flag: str | None, variable: str | None) -> None:
    message = (
        "LLM navigation needs a model: pass --model, set BOMBARDA_MODEL, set llm.model in the "
        "configuration file, or use --blind to test without an LLM; see `bombarda --help`"
    )

    _refused(RunFlags(model=flag), message, environment_model=variable)


@pytest.mark.parametrize("flag", ["model", "api_base"])
def test_llm_flags_are_refused_with_blind(flag: str) -> None:
    flags = replace(RunFlags(blind=True), **{flag: "http://localhost:11434"})

    _refused(flags, f"--{flag.replace('_', '-')} cannot be used with --blind")


def test_the_variable_is_ignored_with_blind() -> None:
    options = validate_run_flags(RunFlags(blind=True), environment_model="ollama/x")

    assert options.session.model is None


@pytest.mark.parametrize(
    "url", ["http://localhost:11434", "https://llm.example.com/v1", "HTTP://[::1]:8000"]
)
def test_http_endpoints_are_accepted(url: str) -> None:
    options = validate_run_flags(RunFlags(model="ollama/x", api_base=url))

    assert options.api_base == url


@pytest.mark.parametrize(
    "url",
    [
        "",
        "localhost:11434",
        "ftp://example.com",
        "http://",
        "http://:11434",
        "http://localhost:port",
        "http://localhost:70000",
        "http://[::1",
        "http://local host",
        "http://localhost\n",
    ],
)
def test_other_endpoints_are_refused(url: str) -> None:
    _refused(RunFlags(api_base=url), "--api-base must be an http or https URL with a host")


def test_the_endpoint_is_never_repeated() -> None:
    url = "ftp://user:hunter2@example.com"

    with pytest.raises(FlagError) as refusal:
        validate_run_flags(RunFlags(api_base=url), environment_model="ollama/x")
    accepted = validate_run_flags(
        RunFlags(model="ollama/x", api_base="http://user:hunter2@example.com")
    )

    assert "hunter2" not in str(refusal.value)
    assert "hunter2" not in repr(RunFlags(api_base=url))
    assert "hunter2" not in repr(accepted)
    assert "hunter2" not in summarize(accepted)


# --- The configuration file --------------------------------------------------------------------

_FILE = FileConfig(model="ollama/file", api_base="http://file.invalid:11434")
_TYPED_BASE = "http://typed.invalid"


@pytest.mark.parametrize(
    ("flag", "variable", "typed_base", "model", "api_base"),
    [
        (None, None, None, "ollama/file", _FILE.api_base),
        (None, "", None, "ollama/file", _FILE.api_base),
        (None, "  ", None, "ollama/file", _FILE.api_base),
        (None, None, _TYPED_BASE, "ollama/file", _TYPED_BASE),
        (None, "openai/variable", None, "openai/variable", None),
        (None, "openai/variable", _TYPED_BASE, "openai/variable", _TYPED_BASE),
        ("openai/flag", None, None, "openai/flag", None),
        ("openai/flag", "ollama/x", _TYPED_BASE, "openai/flag", _TYPED_BASE),
        # The same name as in the file, but not taken from it.
        ("ollama/file", None, None, "ollama/file", None),
    ],
)
def test_the_file_is_the_last_source_and_its_endpoint_goes_with_its_model(
    flag: str | None,
    variable: str | None,
    typed_base: str | None,
    model: str,
    api_base: str | None,
) -> None:
    flags = RunFlags(model=flag, api_base=typed_base)

    options = validate_run_flags(flags, environment_model=variable, file_config=_FILE)

    assert options.session.model == model
    assert options.api_base == api_base


@pytest.mark.parametrize("flag", ["", " "])
def test_a_blank_flag_is_refused_whatever_the_file_sets(flag: str) -> None:
    with pytest.raises(FlagError, match="LLM navigation needs a model"):
        validate_run_flags(RunFlags(model=flag), file_config=_FILE)


def test_an_endpoint_without_a_model_in_the_file_is_not_used() -> None:
    options = validate_run_flags(
        RunFlags(),
        environment_model="ollama/x",
        file_config=FileConfig(api_base=_FILE.api_base),
    )

    assert options.api_base is None


def test_the_file_is_ignored_with_blind() -> None:
    options = validate_run_flags(RunFlags(blind=True), file_config=_FILE)

    assert options.session.model is None
    assert options.api_base is None


def test_the_missing_model_message_names_the_file() -> None:
    with pytest.raises(FlagError, match=re.escape("set llm.model in /etc/a\\nb.toml, or")):
        validate_run_flags(RunFlags(), config_path=Path("/etc/a\nb.toml"))


def _default_file(content: str) -> Path:
    """Write the default configuration file, in the directory the tests are given."""
    path = Path(os.environ["XDG_CONFIG_HOME"], "bombarda", "config.toml")
    path.parent.mkdir(parents=True)
    path.write_text(content, encoding="utf-8")
    return path


_WITH_MODEL = '[llm]\nmodel = "ollama/file"\napi_base = "http://file.invalid:11434"\n'


@_ENTRY_PATHS
def test_the_default_file_provides_the_model(resolved: list[RunOptions], entry: list[str]) -> None:
    _default_file(_WITH_MODEL)

    _invoke(*entry, "-p", "com.example.app")

    (options,) = resolved
    assert options.session.model == "ollama/file"
    assert options.api_base == "http://file.invalid:11434"
    assert options.config_file is None


def test_without_xdg_config_home_the_file_is_under_the_home(
    resolved: list[RunOptions], monkeypatch: pytest.MonkeyPatch
) -> None:
    path = Path(os.environ["HOME"], ".config", "bombarda", "config.toml")
    path.parent.mkdir(parents=True)
    path.write_text(_WITH_MODEL, encoding="utf-8")
    monkeypatch.delenv("XDG_CONFIG_HOME")

    _invoke()

    assert [options.session.model for options in resolved] == ["ollama/file"]


def test_a_home_that_cannot_be_found_means_the_root(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail() -> Path:
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(Path, "home", fail)
    monkeypatch.delenv("XDG_CONFIG_HOME")

    result = _invoke()

    assert "set llm.model in /.config/bombarda/config.toml" in result.stderr


@pytest.mark.parametrize("option", ["--config", "-c"])
def test_a_given_file_replaces_the_default_one(
    tmp_path: Path, resolved: list[RunOptions], option: str
) -> None:
    _default_file("not toml")
    config = tmp_path / "other.toml"
    config.write_text(_WITH_MODEL, encoding="utf-8")

    _invoke(option, str(config))

    assert [options.session.model for options in resolved] == ["ollama/file"]


@pytest.mark.parametrize(
    ("args", "variable", "model"),
    [
        ([], "openai/variable", "openai/variable"),
        (["--model", "openai/flag"], "openai/variable", "openai/flag"),
    ],
)
def test_the_variable_and_the_flag_leave_the_endpoint_of_the_file(
    resolved: list[RunOptions], args: list[str], variable: str, model: str
) -> None:
    _default_file(_WITH_MODEL)

    _invoke(*args, model_variable=variable)

    (options,) = resolved
    assert options.session.model == model
    assert options.api_base is None


@pytest.mark.parametrize("args", [[], ["--blind"], ["--model", "ollama/x"]])
def test_a_broken_file_stops_the_run_in_every_mode(args: list[str]) -> None:
    path = _default_file('[llm]\napi_base = "ftp://user:hunter2@example.com"\n')

    result = _invoke(*args)

    assert result.exit_code == 2
    assert result.stdout == ""
    assert result.stderr == (
        f"Error: {path}: llm.api_base: must be an http or https URL with a host\n"
    )


def test_a_broken_file_is_reported_before_another_flag() -> None:
    _default_file("[llm]\nmodle = 1\n")

    result = _invoke("--blind", "-p", "app")

    assert "llm.modle: not supported" in result.stderr


def test_a_given_file_is_checked_before_it_is_read(tmp_path: Path) -> None:
    result = _invoke("--blind", "-c", str(tmp_path / "missing.toml"))

    assert result.stderr.startswith("Error: --config: no such file")


# --- Files and folders -------------------------------------------------------------------------


def test_existing_paths_are_accepted(tmp_path: Path) -> None:
    config = _file(tmp_path, "config.toml")
    mapping = _file(tmp_path, "mapping.txt")

    options = _blind(config=config, mapping=mapping, source=tmp_path)

    assert options.config_file == config
    assert options.mapping == mapping
    assert options.source == tmp_path


@pytest.mark.parametrize("name", ["config.yaml", "config", "config.TOML.bak"])
def test_the_configuration_must_be_toml(tmp_path: Path, name: str) -> None:
    _refused(RunFlags(config=_file(tmp_path, name)), "--config must be a .toml file")


def test_a_given_configuration_must_exist(tmp_path: Path) -> None:
    _refused(RunFlags(config=tmp_path / "missing.toml"), "--config: no such file")


@pytest.mark.parametrize("name", ["missing.txt", "folder"])
def test_the_mapping_must_be_an_existing_file(tmp_path: Path, name: str) -> None:
    (tmp_path / "folder").mkdir()

    _refused(RunFlags(mapping=tmp_path / name), "--mapping: no such file")


@pytest.mark.parametrize("name", ["missing", "file.txt", "x" * 300])
def test_the_source_must_be_an_existing_directory(tmp_path: Path, name: str) -> None:
    _file(tmp_path, "file.txt")

    _refused(RunFlags(source=tmp_path / name), "--source: no such directory")


@pytest.mark.parametrize("name", [".", "not-yet-there"])
def test_the_output_folder_need_not_exist(tmp_path: Path, name: str) -> None:
    assert _blind(save=True, out=tmp_path / name).out == tmp_path / name


def test_out_needs_save(tmp_path: Path) -> None:
    _refused(RunFlags(out=tmp_path), "--out has no effect without --save")


def test_out_cannot_be_a_file(tmp_path: Path) -> None:
    flags = RunFlags(save=True, out=_file(tmp_path, "report"))

    _refused(flags, "--out must be a directory, got the file")


def test_an_unusable_output_folder_is_refused(tmp_path: Path) -> None:
    _refused(RunFlags(save=True, out=tmp_path / ("x" * 300)), "--out cannot be used")


def test_no_redact_is_accepted_with_blind() -> None:
    assert _blind(no_redact=True).no_redact


# --- Summary -----------------------------------------------------------------------------------


def test_summary_of_a_chosen_app() -> None:
    options = _blind(package="com.example.app", device="emulator-5554", seed=42, maxima=True)

    assert summarize(options).splitlines() == [
        "Target:     installed app com.example.app",
        "Device:     emulator-5554",
        "Intensity:  maxima",
        "Navigation: blind, no LLM calls",
        "Duration:   30 min of active time",
        "Seed:       42",
    ]


def test_summary_of_the_other_targets(tmp_path: Path) -> None:
    apk = _file(tmp_path, "app.apk")
    interactive = validate_run_flags(RunFlags(model="ollama/x", duration=1440))

    assert f"Target:     APK file {apk}" in summarize(_blind(apk=apk))
    assert "Target:     chosen interactively" in summarize(interactive)
    assert "Device:     detected automatically" in summarize(interactive)
    assert "Navigation: LLM, model ollama/x" in summarize(interactive)
    assert "Duration:   1440 min of active time" in summarize(interactive)


# --- Command line ------------------------------------------------------------------------------


@_ENTRY_PATHS
@pytest.mark.parametrize("short", [False, True], ids=["long", "short"])
def test_every_flag_reaches_the_options(
    tmp_path: Path, resolved: list[RunOptions], entry: list[str], short: bool
) -> None:
    apk = _file(tmp_path, "app.apk")
    config = _file(tmp_path, "config.toml")
    mapping = _file(tmp_path, "mapping.txt")
    out = tmp_path / "reports"
    flags = [
        "-a" if short else "--apk", str(apk),
        "-d" if short else "--device", "emulator-5554",
        "--platform", "android",
        "-m" if short else "--maxima",
        "-t" if short else "--duration", "10",
        "--seed", "42",
        "--model", "ollama/llama3.1",
        "--api-base", "http://localhost:11434",
        "-c" if short else "--config", str(config),
        "--mapping", str(mapping),
        "--source", str(tmp_path),
        "-s" if short else "--save",
        "-o" if short else "--out", str(out),
        "--polite",
        "--wipe",
        "--no-pin",
        "--ci",
        "--no-redact",
    ]  # fmt: skip

    result = _invoke(*entry, *flags)

    assert result.exit_code == 2, result.output
    (options,) = resolved
    assert options.apk == apk
    assert options.device == DeviceId("emulator-5554")
    assert options.session.intensity is IntensityProfile.MAXIMA
    assert options.session.navigation is NavigationMode.LLM
    assert options.session.active_duration == timedelta(minutes=10)
    assert options.session.seed == Seed(42)
    assert options.session.model == "ollama/llama3.1"
    assert options.api_base == "http://localhost:11434"
    assert options.config_file == config
    assert options.mapping == mapping
    assert options.source == tmp_path
    assert options.out == out
    assert all((options.save, options.polite, options.wipe, options.no_pin, options.ci))
    assert options.no_redact


@_ENTRY_PATHS
@pytest.mark.parametrize(("package", "blind"), [("--package", "--blind"), ("-p", "-b")])
def test_package_and_blind_reach_the_options(
    resolved: list[RunOptions], entry: list[str], package: str, blind: str
) -> None:
    result = _invoke(*entry, package, "com.example.app", blind)

    assert result.exit_code == 0, result.output
    (options,) = resolved
    assert options.package == PackageName("com.example.app")
    assert options.session.navigation is NavigationMode.BLIND


def test_the_model_variable_reaches_the_options(resolved: list[RunOptions]) -> None:
    _invoke(model_variable="ollama/llama3.1")

    assert [options.session.model for options in resolved] == ["ollama/llama3.1"]


def test_a_name_that_is_not_utf8_is_escaped_in_the_summary(tmp_path: Path) -> None:
    apk = _file(tmp_path, "a\udcff.apk")  # the byte 0xff, as Python reads it from the file system

    result = _invoke("-a", str(apk), "--blind")

    assert result.exit_code == 0
    assert "a\\udcff.apk" in result.stdout


@_ENTRY_PATHS
def test_a_valid_run_prints_the_session_and_runs_it(entry: list[str]) -> None:
    result = _invoke(*entry, "-p", "com.example.app", "--blind", "--seed", "42")

    assert result.exit_code == 0
    assert result.stdout.splitlines() == [
        "Target:     installed app com.example.app",
        "Device:     detected automatically",
        "Intensity:  light",
        "Navigation: blind, no LLM calls",
        "Duration:   3 min of active time",
        "Seed:       42",
        "Using:      fake-emulator (started by Bombarda, which stops it)",
        "Running a light session for 3 min: Ctrl+C stops it",
        "Session ended: active time used up",
        "Time:       active 3 min 00 s, setup 10 s, total 4 min 00 s",
        "Commands:   12 executed",
        "Findings:   No crashes or ANRs found",
        "Seed:       42",
    ]
    assert result.stderr == "no device is ready: starting an emulator\n"


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--blind", "-a", "app.xapk"], "--apk accepts only .apk and .apks files"),
        (["--blind", "-p", "app"], "invalid package name"),
        (["--blind", "--seed", "-1"], "a seed is in the range"),
        (["--blind", "-t", "0"], "--duration is from 1 to 1440 minutes"),
        ([], "see `bombarda --help`"),
        (["run"], "see `bombarda --help`"),
    ],
)
def test_a_refused_input_is_one_line_and_exits_2(args: list[str], message: str) -> None:
    result = _invoke(*args)

    assert result.exit_code == 2
    assert result.stdout == ""
    (line,) = result.stderr.splitlines()
    assert line.startswith("Error: ")
    assert message in line


@pytest.mark.parametrize(
    "args",
    [
        ["--blind", "-t", "ten"],
        ["--seed", "1.5"],
        ["--unknown"],
        ["--model"],
        ["-p", "com.example.app", "doctor"],
        ["--blind", "list"],
        ["doctor", "-p", "com.example.app"],
        ["list", "--blind"],
    ],
)
def test_malformed_command_lines_exit_2(args: list[str]) -> None:
    result = _invoke(*args)

    assert result.exit_code == 2
    assert "Running" not in result.output
    assert "Traceback" not in result.output


def test_run_help_shows_every_flag_under_the_two_axes() -> None:
    result = _invoke("run", "--help")

    text = _plain(result.output)
    assert result.exit_code == 0
    assert "Intensity: how hard the session pushes" in text
    assert "Navigation: how the app is explored" in text
    for flag in (
        "--apk", "--package", "--device", "--platform", "--maxima", "--blind", "--duration",
        "--seed", "--model", "--api-base", "--config", "--mapping", "--source", "--save",
        "--out", "--polite", "--wipe", "--no-pin", "--ci", "--no-redact",
    ):  # fmt: skip
        assert flag in text
    assert "navigation with a model comes later" in text


def test_help_after_a_flag_is_the_help_of_run() -> None:
    result = _invoke("--blind", "--help")

    assert result.exit_code == 0
    assert "run [OPTIONS]" in _plain(result.output)
