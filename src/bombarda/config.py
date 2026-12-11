# SPDX-License-Identifier: Apache-2.0
"""Loading and validation of the TOML configuration file (ADR-0034).

The Pydantic models never leave this module: `load_config` returns a `FileConfig`. Every refusal
is a `ConfigError` of one line that names the file and never repeats a value, since a value may
be a credential.
"""

import stat
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator
from pydantic_core import ErrorDetails

# Where the file is, under the configuration directory of the user.
_DEFAULT_NAME = Path("bombarda", "config.toml")

# What to say for the errors of Pydantic whose own message would name a private class.
_ERRORS = {
    "extra_forbidden": "not supported",
    "model_type": "must be a table",
    "string_type": "must be a string",
}


class ConfigError(ValueError):
    """The configuration file cannot be used."""


@dataclass(frozen=True)
class FileConfig:
    """What the configuration file sets, `None` for what it leaves out."""

    model: str | None = None
    api_base: str | None = field(default=None, repr=False)  # may hold credentials
    avd: str | None = None


class _Table(BaseModel):
    """A table of the file: unknown keys are refused and no type is converted."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


def _not_blank(value: str | None) -> str | None:
    if value is not None and not value.strip():
        raise ValueError("must not be blank")
    return value


class _Llm(_Table):
    model: str | None = None
    api_base: str | None = None

    _model_not_blank = field_validator("model")(_not_blank)

    @field_validator("api_base")
    @classmethod
    def http_url(cls, value: str | None) -> str | None:
        if value is not None and not is_http_url(value):
            raise ValueError("must be an http or https URL with a host")
        return value


class _Emulator(_Table):
    avd: str | None = None

    _avd_not_blank = field_validator("avd")(_not_blank)


class _File(_Table):
    llm: _Llm = _Llm()
    emulator: _Emulator = _Emulator()


def is_http_url(url: str) -> bool:
    """Whether `url` is an http or https URL with a host, as an API base has to be."""
    if any(character.isspace() or not character.isprintable() for character in url):
        return False
    try:
        parts = urlsplit(url)
        _ = parts.port  # raises on a port that is not a number from 0 to 65535
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.hostname)


def one_line(text: str) -> str:
    """Escape what would break a message over lines or cannot be printed, as in a path."""
    return "".join(
        character if character.isprintable() else character.encode("unicode_escape").decode()
        for character in text
    )


def default_config_path(environ: Mapping[str, str], home: Path) -> Path:
    """Return the path of the file read when none is given.

    `XDG_CONFIG_HOME` is honored when it is an absolute path, as its specification asks.
    """
    base = Path(environ.get("XDG_CONFIG_HOME", ""))
    if not base.is_absolute():
        base = home / ".config"
    return base / _DEFAULT_NAME


def select_model(
    environment_model: str | None, file_config: FileConfig
) -> tuple[str | None, str | None, str]:
    """The model of a command without `--model`, its API base, and what named it.

    `BOMBARDA_MODEL`, when it is not blank, comes before the file, and the API base of the file
    belongs to the model of the file (ADR-0034).
    """
    if environment_model is not None and environment_model.strip():
        return environment_model, None, "BOMBARDA_MODEL"
    if file_config.model is None:
        return None, file_config.api_base, ""
    return file_config.model, file_config.api_base, "the configuration file"


def load_config(path: Path, *, explicit: bool) -> FileConfig:
    """Read and validate the configuration file at `path`.

    `explicit` is true for a file the user asked for, which has to exist. A default file that is
    missing sets nothing. Raise `ConfigError` if the file cannot be used.
    """
    try:
        content = _read(path)
        if content is None:
            if not explicit:
                return FileConfig()
            raise ConfigError("no such file")
        tables = _File.model_validate(_parse(content))
    except ConfigError as error:
        raise ConfigError(one_line(f"{path}: {error}")) from None
    except ValidationError as error:
        first = error.errors(include_input=False, include_url=False)[0]
        raise ConfigError(one_line(f"{path}: {_describe(first)}")) from None
    return FileConfig(model=tables.llm.model, api_base=tables.llm.api_base, avd=tables.emulator.avd)


def _read(path: Path) -> bytes | None:
    """Return the bytes of the file, or `None` when there is nothing at `path`."""
    try:
        # Checked before opening: reading a named pipe would block.
        if not stat.S_ISREG(path.stat().st_mode):
            raise ConfigError("not a regular file")
        return path.read_bytes()
    except (FileNotFoundError, NotADirectoryError):
        if path.is_symlink():
            raise ConfigError("a link to a file that does not exist") from None
        return None
    except OSError as error:
        raise ConfigError(f"cannot be read: {error.strerror}") from None


def _parse(content: bytes) -> dict[str, object]:
    # No error is chained: the exceptions of the decoder and of the parser hold the content.
    try:
        return tomllib.loads(content.decode())
    except UnicodeDecodeError:
        raise ConfigError("not valid UTF-8") from None
    except tomllib.TOMLDecodeError as error:
        # The message holds the line and the column, and at most a key or a single character.
        raise ConfigError(f"invalid TOML: {error}") from None
    except ValueError:  # Python limits the digits of an integer
        raise ConfigError("invalid TOML: a number is too long") from None
    except RecursionError:
        raise ConfigError("invalid TOML: too deeply nested") from None


def _describe(error: ErrorDetails) -> str:
    key = ".".join(str(part) for part in error["loc"])
    message = _ERRORS.get(error["type"], error["msg"].removeprefix("Value error, "))
    return f"{key}: {message}"
