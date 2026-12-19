# SPDX-License-Identifier: Apache-2.0
"""The configuration file: where it is, how it is read and what it refuses (ADR-0034)."""

import os
import re
from dataclasses import asdict, fields
from pathlib import Path

import pytest

from bombarda.config import (
    ConfigError,
    FileConfig,
    default_config_path,
    is_http_url,
    load_config,
    select_model,
)
from bombarda.domain.text import one_line

_EXAMPLE = Path(__file__).resolve().parents[1] / "config.example.toml"
_SECRET = "hunter2"
_EXPLICIT = pytest.mark.parametrize("explicit", [True, False], ids=["explicit", "default"])


def _write(directory: Path, content: str | bytes) -> Path:
    path = directory / "config.toml"
    path.write_bytes(content.encode() if isinstance(content, str) else content)
    return path


def _refusal(path: Path, *, explicit: bool = True) -> str:
    """The message of the refusal, checked to be one line that starts with the path."""
    with pytest.raises(ConfigError) as refusal:
        load_config(path, explicit=explicit)
    message = str(refusal.value)
    assert message.startswith(f"{one_line(str(path))}: ")
    assert message.isprintable()
    assert refusal.value.__suppress_context__
    return message.removeprefix(f"{one_line(str(path))}: ")


# --- Where the file is -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "environ",
    [{}, {"XDG_CONFIG_HOME": ""}, {"XDG_CONFIG_HOME": "relative/config"}],
    ids=["unset", "empty", "relative"],
)
def test_the_default_path_is_under_the_home(environ: dict[str, str]) -> None:
    path = default_config_path(environ, Path("/home/someone"))

    assert path == Path("/home/someone/.config/bombarda/config.toml")


def test_an_absolute_xdg_config_home_is_honored() -> None:
    path = default_config_path({"XDG_CONFIG_HOME": "/etc/xdg"}, Path("/home/someone"))

    assert path == Path("/etc/xdg/bombarda/config.toml")


# --- Values ------------------------------------------------------------------------------------


def test_both_values_are_read(tmp_path: Path) -> None:
    path = _write(tmp_path, '[llm]\nmodel = "ollama/x"\napi_base = "http://localhost:11434"\n')

    config = load_config(path, explicit=True)

    assert config == FileConfig(model="ollama/x", api_base="http://localhost:11434")


@pytest.mark.parametrize("content", ["", "# nothing\n", "[llm]\n", "llm = {}\n"])
def test_both_values_are_optional(tmp_path: Path, content: str) -> None:
    assert load_config(_write(tmp_path, content), explicit=True) == FileConfig()


def test_the_endpoint_is_not_shown(tmp_path: Path) -> None:
    path = _write(tmp_path, f'[llm]\napi_base = "http://user:{_SECRET}@localhost"\n')

    config = load_config(path, explicit=False)

    assert config.api_base is not None
    assert _SECRET not in repr(config)


# --- Missing and unusable files ----------------------------------------------------------------


def test_a_missing_default_file_sets_nothing(tmp_path: Path) -> None:
    assert load_config(tmp_path / "bombarda" / "config.toml", explicit=False) == FileConfig()


def test_a_default_file_under_a_file_is_missing(tmp_path: Path) -> None:
    parent = _write(tmp_path, "")

    assert load_config(parent / "config.toml", explicit=False) == FileConfig()


def test_a_missing_file_that_was_asked_for_is_refused(tmp_path: Path) -> None:
    assert _refusal(tmp_path / "missing.toml") == "no such file"


@_EXPLICIT
def test_a_dangling_link_is_refused(tmp_path: Path, explicit: bool) -> None:
    link = tmp_path / "config.toml"
    link.symlink_to(tmp_path / "gone.toml")

    assert _refusal(link, explicit=explicit) == "a link to a file that does not exist"


def test_a_link_to_a_file_is_followed(tmp_path: Path) -> None:
    link = tmp_path / "link.toml"
    link.symlink_to(_write(tmp_path, '[llm]\nmodel = "ollama/x"\n'))

    assert load_config(link, explicit=False).model == "ollama/x"


@_EXPLICIT
@pytest.mark.parametrize("kind", ["directory", "pipe"])
def test_what_is_not_a_regular_file_is_refused(tmp_path: Path, kind: str, explicit: bool) -> None:
    path = tmp_path / "config.toml"
    if kind == "directory":
        path.mkdir()
    else:
        os.mkfifo(path)

    assert _refusal(path, explicit=explicit) == "not a regular file"


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads files without permission")
@pytest.mark.parametrize("closed", ["file", "directory"])
def test_an_unreadable_file_is_refused(tmp_path: Path, closed: str) -> None:
    directory = tmp_path / "closed"
    directory.mkdir()
    path = _write(directory, "")
    target = path if closed == "file" else directory
    mode = target.stat().st_mode
    target.chmod(0)

    try:
        assert _refusal(path, explicit=False) == "cannot be read: Permission denied"
    finally:
        target.chmod(mode)


def test_a_path_with_a_line_break_stays_on_one_line(tmp_path: Path) -> None:
    assert _refusal(tmp_path / "a\nb.toml") == "no such file"


# --- Invalid content ---------------------------------------------------------------------------


def test_text_that_is_not_utf8_is_refused(tmp_path: Path) -> None:
    assert _refusal(_write(tmp_path, b'[llm]\nmodel = "\xff"\n')) == "not valid UTF-8"


def test_a_syntax_error_names_the_line_and_not_the_value(tmp_path: Path) -> None:
    message = _refusal(_write(tmp_path, f"[llm]\nmodel = {_SECRET}\n"))

    assert message == "invalid TOML: Invalid value (at line 2, column 9)"


@pytest.mark.parametrize(
    "content", ["a = " + "1" * 5000, "a = " + "[" * 100_000], ids=["long number", "deep nesting"]
)
def test_what_the_parser_cannot_hold_is_refused(tmp_path: Path, content: str) -> None:
    assert _refusal(_write(tmp_path, content)).startswith("invalid TOML: ")


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (f'[llm]\nmodle = "{_SECRET}"\n', "llm.modle: not supported"),
        (f'model = "{_SECRET}"\n', "model: not supported"),
        (f'[credentials]\npassword = "{_SECRET}"\n', "credentials: not supported"),
        (f'[llm]\n"a\\nb" = "{_SECRET}"\n', "llm.a\\nb: not supported"),
        (f'llm = "{_SECRET}"\n', "llm: must be a table"),
        (f'[[llm]]\nmodel = "{_SECRET}"\n', "llm: must be a table"),
        ("[llm]\nmodel = 31337\n", "llm.model: must be a string"),
        (f'[llm]\napi_base = ["{_SECRET}"]\n', "llm.api_base: must be a string"),
        ('[llm]\nmodel = ""\n', "llm.model: must not be blank"),
        ('[llm]\nmodel = "  "\n', "llm.model: must not be blank"),
        (
            f'[llm]\napi_base = "ftp://user:{_SECRET}@example.com"\n',
            "llm.api_base: must be an http or https URL with a host",
        ),
    ],
)
def test_a_refused_key_is_named_and_no_value_is_repeated(
    tmp_path: Path, content: str, message: str
) -> None:
    refusal = _refusal(_write(tmp_path, content))

    assert refusal == message
    assert _SECRET not in refusal
    assert "31337" not in refusal


# --- The example file --------------------------------------------------------------------------


def test_the_example_file_sets_nothing_as_it_is() -> None:
    assert load_config(_EXAMPLE, explicit=True) == FileConfig()


def test_the_example_file_lists_every_key(tmp_path: Path) -> None:
    text = _EXAMPLE.read_text(encoding="utf-8")
    uncommented, count = re.subn(r"(?m)^# (\w+ = )", r"\1", text)

    config = load_config(_write(tmp_path, uncommented), explicit=True)

    assert count == len(fields(FileConfig))
    assert all(value is not None for value in asdict(config).values())


# --- Endpoints ---------------------------------------------------------------------------------


@pytest.mark.parametrize("url", ["http://localhost:11434", "HTTPS://[::1]/v1"])
def test_an_http_url_with_a_host(url: str) -> None:
    assert is_http_url(url)


@pytest.mark.parametrize("url", ["", "localhost:11434", "http://", "http://[::1", "http://a b"])
def test_anything_else_is_not_an_endpoint(url: str) -> None:
    assert not is_http_url(url)


# --- The emulator ------------------------------------------------------------------------------


def test_the_avd_is_read(tmp_path: Path) -> None:
    path = _write(tmp_path, '[emulator]\navd = "Pixel_API_36"\n')

    assert load_config(path, explicit=True) == FileConfig(avd="Pixel_API_36")


@pytest.mark.parametrize("content", ["[emulator]\n", "emulator = {}\n"])
def test_the_avd_is_optional(tmp_path: Path, content: str) -> None:
    assert load_config(_write(tmp_path, content), explicit=True) == FileConfig()


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ('[emulator]\navd = ""\n', "emulator.avd: must not be blank"),
        ('[emulator]\navd = "  "\n', "emulator.avd: must not be blank"),
        ("[emulator]\navd = 36\n", "emulator.avd: must be a string"),
        ('[emulator]\ngpu = "host"\n', "emulator.gpu: not supported"),
        ('emulator = "Pixel"\n', "emulator: must be a table"),
    ],
)
def test_a_refused_emulator_table(tmp_path: Path, content: str, message: str) -> None:
    assert _refusal(_write(tmp_path, content)) == message


@pytest.mark.parametrize(
    ("variable", "expected"),
    [
        ("openai/v", ("openai/v", None, "BOMBARDA_MODEL")),
        ("  ", ("openai/f", "http://127.0.0.1:1", "the configuration file")),
        (None, ("openai/f", "http://127.0.0.1:1", "the configuration file")),
    ],
)
def test_selects_the_variable_before_the_file_without_its_endpoint(
    variable: str | None, expected: tuple[str, str | None, str]
) -> None:
    file_config = FileConfig(model="openai/f", api_base="http://127.0.0.1:1")

    assert select_model(variable, file_config) == expected


def test_selects_no_model_when_nothing_names_one() -> None:
    assert select_model(None, FileConfig()) == (None, None, "")
