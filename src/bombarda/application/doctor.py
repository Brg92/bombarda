# SPDX-License-Identifier: Apache-2.0
"""`bombarda doctor`: what a session needs, checked and explained (ADR-0039).

The facts come from the ports; the statuses and the advice are decided here. Only what stops
every session is an error. The checks run concurrently, each one bounded in time, and their
lines keep a fixed order.
"""

import asyncio
import shlex
from collections.abc import Callable, Coroutine, Mapping, Sequence
from dataclasses import dataclass, field
from functools import partial
from typing import Any
from urllib.parse import urlsplit

from bombarda.domain.diagnostics import (
    NO_USB_ACCESS,
    AdbDeviceState,
    BombardaEmulator,
    CheckResult,
    CheckStatus,
    JavaReport,
    RetraceReport,
    ToolReport,
    add_blocked_devices,
)
from bombarda.domain.errors import PortError
from bombarda.domain.hosts import is_loopback
from bombarda.domain.ports import HostDiagnostics, LlmEndpointProbe
from bombarda.domain.text import one_line

_OK = CheckStatus.OK
_WARNING = CheckStatus.WARNING
_ERROR = CheckStatus.ERROR
# The group and the others can read: 0o040 and 0o004.
_READABLE_BY_OTHERS = 0o044

_JAVA_MAJOR = 17  # what the launcher of `retrace` enforces (spike S-10)
_OLLAMA_PROVIDERS = ("ollama", "ollama_chat")
_OLLAMA_PORT = 11434
_OLLAMA_URL = f"http://127.0.0.1:{_OLLAMA_PORT}"
_RECOMMENDED_MODEL = "qwen2.5:7b"  # spike S-09
# The variable of the key of each provider, as LiteLLM names them.
_KEY_VARIABLES = {
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "groq": "GROQ_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "openai": "OPENAI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}

_INSTALL_PLATFORM_TOOLS = "install the Android SDK Platform-Tools and add them to PATH"
_INSTALL_CMDLINE_TOOLS = "install the Android SDK Command-line Tools (latest) from the SDK Manager"
_INSTALL_JAVA = "install JDK 17 or later and set JAVA_HOME, or add its java to PATH"


@dataclass(frozen=True)
class ConfigState:
    """The configuration file a session would read: where, whether it is there, what is wrong."""

    path: str
    found: bool
    error: str = ""
    # The permission bits of the file when it exists and could be read: a fact for `doctor`, which
    # decides what it means.
    mode: int | None = None


@dataclass(frozen=True)
class ModelChoice:
    """The model a session would use without `--model`, and what named it."""

    model: str | None = None
    api_base: str | None = field(default=None, repr=False)  # may hold credentials
    source: str = ""


@dataclass(frozen=True)
class DoctorLimits:
    """Seconds each question to a port may take; the adapters have shorter bounds of their own."""

    check: float = 12.0
    retrace: float = 40.0
    model: float = 8.0


@dataclass(frozen=True)
class DoctorReport:
    results: tuple[CheckResult, ...]

    def count(self, status: CheckStatus) -> int:
        return sum(result.status is status for result in self.results)

    @property
    def failed(self) -> bool:
        return self.count(_ERROR) > 0


class DoctorCheckUseCase:
    def __init__(
        self,
        diagnostics: HostDiagnostics,
        models: LlmEndpointProbe,
        limits: DoctorLimits | None = None,
    ) -> None:
        self._host = diagnostics
        self._models = models
        self._limits = limits or DoctorLimits()

    async def run(
        self, config: ConfigState, choice: ModelChoice, environ: Mapping[str, str]
    ) -> DoctorReport:
        """Check everything. `environ` is read for the addresses and the keys of the models."""
        limit = self._limits
        groups = await asyncio.gather(
            self._guarded("adb", _ERROR, limit.check, self._adb),
            self._server_and_devices(),
            self._guarded("aapt2", _WARNING, limit.check, self._aapt2),
            self._java_and_retrace(),
            _config(config),
            self._guarded(
                "model", _WARNING, limit.model, partial(self._model, config, choice, environ)
            ),
            self._guarded("emulator", _WARNING, limit.check, self._emulator),
            self._guarded("kvm", _WARNING, limit.check, self._kvm),
            self._guarded("emulators", _WARNING, limit.check, self._left_running),
        )
        return DoctorReport(tuple(result for group in groups for result in group))

    async def _guarded(
        self,
        name: str,
        status: CheckStatus,
        limit: float,
        check: Callable[[], Coroutine[Any, Any, Sequence[CheckResult]]],
    ) -> Sequence[CheckResult]:
        """The lines of one check, or one line that says why it could not be made."""
        try:
            return await asyncio.wait_for(check(), limit)
        except TimeoutError:
            return [
                CheckResult(
                    name,
                    status,
                    f"timed out after {limit:g} s",
                    "run `bombarda doctor` again; if it repeats, check what hangs",
                )
            ]
        except PortError as error:
            return [CheckResult(name, status, str(error), "fix the cause and run it again")]

    async def _adb(self) -> list[CheckResult]:
        report = await self._host.adb()
        if report.path is None:
            return [CheckResult("adb", _ERROR, "not found on PATH", _INSTALL_PLATFORM_TOOLS)]
        if report.version is None:
            detail = f"{report.path}: {report.problem}"
            return [CheckResult("adb", _ERROR, detail, _INSTALL_PLATFORM_TOOLS)]
        return [CheckResult("adb", _OK, _found(report))]

    async def _server_and_devices(self) -> Sequence[CheckResult]:
        reachable = False

        async def server_check() -> list[CheckResult]:
            nonlocal reachable
            server = await self._host.adb_server()
            reachable = server.answers
            if server.problem:
                advice = "set ANDROID_ADB_SERVER_PORT to a port from 1 to 65535, or unset it"
                return [CheckResult("adb server", _ERROR, server.problem, advice)]
            if server.answers:
                return [CheckResult("adb server", _OK, f"answers at {server.address}")]
            if server.local:
                detail = f"not running at {server.address}"
                advice = "Bombarda starts it with the adb on PATH; `adb start-server` does it now"
                return [CheckResult("adb server", _WARNING, detail, advice)]
            advice = "start the server on that host, or unset ANDROID_ADB_SERVER_HOST"
            detail = f"no answer from {server.address}"
            return [CheckResult("adb server", _ERROR, detail, advice)]

        server = await self._guarded("adb server", _ERROR, self._limits.check, server_check)
        blocked, unknown = await self._blocked_devices()
        if not reachable:
            # A device that cannot be opened is seen without a server (ADR-0044).
            if blocked:
                return [*server, *unknown, *map(_device, blocked)]
            advice = "see the adb server line; the devices are listed once it answers"
            return [*server, *unknown, CheckResult("device", _WARNING, "not checked", advice)]
        return [*server, *unknown, *await self._devices(blocked)]

    async def _blocked_devices(
        self,
    ) -> tuple[Sequence[AdbDeviceState], Sequence[CheckResult]]:
        """The devices on USB that cannot be opened, or the line that says why not known."""
        limit = self._limits.check
        try:
            return await asyncio.wait_for(self._host.usb_devices_without_access(), limit), ()
        except (TimeoutError, PortError) as error:
            reason = str(error) or f"timed out after {limit:g} s"
            detail = f"USB access not checked: {reason}"
            advice = "run `bombarda doctor` again; if it repeats, check what hangs"
            return (), [CheckResult("device", _WARNING, detail, advice)]

    async def _devices(self, blocked: Sequence[AdbDeviceState]) -> Sequence[CheckResult]:
        limit = self._limits.check
        try:
            known = await asyncio.wait_for(self._host.adb_devices(), limit)
        except (TimeoutError, PortError) as error:
            reason = str(error) or f"timed out after {limit:g} s"
            advice = "restart the server: `adb kill-server`, then `adb start-server`"
            return [CheckResult("device", _ERROR, reason, advice), *map(_device, blocked)]
        devices = add_blocked_devices(known, blocked)
        if not devices:
            advice = "connect a phone with USB debugging on, or start an emulator"
            return [CheckResult("device", _WARNING, "no device connected", advice)]
        return [_device(device) for device in devices]

    async def _aapt2(self) -> list[CheckResult]:
        report = await self._host.aapt2()
        advice = "install the Android SDK Build-Tools and set ANDROID_HOME"
        if report.path is None:
            return [CheckResult("aapt2", _WARNING, "not found", advice)]
        if report.version is None:
            detail = f"{report.path}: {report.problem}"
            return [CheckResult("aapt2", _WARNING, detail, advice)]
        return [CheckResult("aapt2", _OK, _found(report))]

    async def _java_and_retrace(self) -> Sequence[CheckResult]:
        # In this order: the advice about `retrace` depends on what Java there is.
        usable = False

        async def java_check() -> list[CheckResult]:
            nonlocal usable
            java = await self._host.java()
            usable = _usable_java(java)
            return [_java(java)]

        async def retrace_check() -> list[CheckResult]:
            return [_retrace(await self._host.retrace(), usable)]

        limit = self._limits
        java = await self._guarded("java", _WARNING, limit.check, java_check)
        retrace = await self._guarded("retrace", _WARNING, limit.retrace, retrace_check)
        return [*java, *retrace]

    async def _model(
        self, config: ConfigState, choice: ModelChoice, environ: Mapping[str, str]
    ) -> list[CheckResult]:
        if choice.model is None:
            if config.error:
                detail = "not checked: the configuration file cannot be used"
                return [CheckResult("model", _WARNING, detail, "fix the configuration file")]
            return [await self._without_model(environ)]
        provider = choice.model.partition("/")[0] if "/" in choice.model else ""
        label = f"{choice.model} (from {choice.source})"
        base = choice.api_base
        if base is None and provider in _OLLAMA_PROVIDERS:
            # The variable LiteLLM reads for the address of Ollama.
            base = environ.get("OLLAMA_API_BASE") or _OLLAMA_URL
        local = None if base is None else _on_this_host(base)
        if local is None:
            return [_not_contacted(label, provider, environ)]
        if provider in _OLLAMA_PROVIDERS:
            return [await self._ollama(label, choice.model.partition("/")[2], local)]
        return [await self._compatible(label, f"{local.rstrip('/')}/models")]

    async def _without_model(self, environ: Mapping[str, str]) -> CheckResult:
        url = _ollama_host(environ.get("OLLAMA_HOST", "")) or _OLLAMA_URL
        blind = "--blind works without one"
        try:
            names = await self._models.ollama_models(url)
        except PortError:
            detail = "no model is configured: an LLM session needs --model, "
            detail += "BOMBARDA_MODEL or [llm] model"
            return CheckResult("model", _WARNING, detail, f"configure one; {blind}")
        detail = f"no model is configured; an Ollama server answers at {url}"
        if not names:
            advice = f"run `ollama pull {_RECOMMENDED_MODEL}` and configure it; {blind}"
            return CheckResult("model", _WARNING, detail, advice)
        name = _RECOMMENDED_MODEL if _RECOMMENDED_MODEL in names else names[0]
        advice = f'set [llm] model = "ollama/{name}" or BOMBARDA_MODEL'
        if name != _RECOMMENDED_MODEL:
            advice += f" (recommended: ollama/{_RECOMMENDED_MODEL}, see the README)"
        return CheckResult("model", _WARNING, detail, f"{advice}; {blind}")

    async def _ollama(self, label: str, wanted: str, url: str) -> CheckResult:
        try:
            names = await self._models.ollama_models(url)
        except PortError as error:
            advice = "start the Ollama server (`ollama serve`), or fix its address"
            return CheckResult("model", _WARNING, f"{label}: {error}", advice)
        asked = f"{url.rstrip('/')}/api/tags"
        if wanted in names or (":" not in wanted and f"{wanted}:latest" in names):
            return CheckResult("model", _OK, f"{label}: listed by {asked}")
        detail = f"{label}: not listed by {asked}"
        return CheckResult("model", _WARNING, detail, f"run `ollama pull {wanted}`")

    async def _compatible(self, label: str, url: str) -> CheckResult:
        try:
            status = await self._models.http_status(url)
        except PortError as error:
            advice = "start the model server, or fix its address"
            return CheckResult("model", _WARNING, f"{label}: {error}", advice)
        # A server that asks for a key answers, which is what is asked here.
        if 200 <= status < 300 or status in (401, 403):
            return CheckResult("model", _OK, f"{label}: {url} answers HTTP {status}")
        advice = "check the API base: its /models should answer"
        return CheckResult("model", _WARNING, f"{label}: {url} answers HTTP {status}", advice)

    async def _emulator(self) -> list[CheckResult]:
        report = await self._host.emulator()
        if report.path is None:
            advice = (
                "install the Android Emulator package and set ANDROID_HOME; it is needed only "
                "with no device connected"
            )
            return [CheckResult("emulator", _WARNING, "not found", advice)]
        return [CheckResult("emulator", _OK, f"at {report.path}")]

    async def _kvm(self) -> list[CheckResult]:
        problem = await self._host.acceleration_problem()
        if not problem:
            return [CheckResult("kvm", _OK, "/dev/kvm is usable")]
        detail, _, advice = problem.partition(": ")
        return [CheckResult("kvm", _WARNING, detail, advice or "enable hardware virtualization")]

    async def _left_running(self) -> list[CheckResult]:
        emulators = await self._host.emulators_left_running()
        if not emulators:
            return [CheckResult("emulators", _OK, "no orphan left by Bombarda")]
        return [_left(emulator) for emulator in emulators]


async def _config(config: ConfigState) -> list[CheckResult]:
    if config.error:
        advice = "fix the file, or name another one with --config"
        return [CheckResult("config", _ERROR, config.error, advice)]
    if not config.found:
        return [CheckResult("config", _OK, f"no file at {config.path}: defaults apply")]
    if config.mode is not None and config.mode & _READABLE_BY_OTHERS:
        # The file can hold the address of an endpoint with its credentials.
        detail = f"{one_line(config.path)} can be read by other users"
        advice = f"chmod 600 {shlex.quote(one_line(config.path))}"
        return [CheckResult("config", _WARNING, detail, advice)]
    return [CheckResult("config", _OK, config.path)]


def _found(report: ToolReport) -> str:
    return f"{report.version} at {report.path}"


def _device(device: AdbDeviceState) -> CheckResult:
    detail = f"{device.serial}: {device.state}"
    if device.usable:
        return CheckResult("device", _OK, detail)
    state = device.state
    if state == "unauthorized":
        advice = "accept the USB debugging prompt on the device"
    elif state == "offline":
        advice = "replug the cable, or run `adb reconnect offline`"
    elif state == NO_USB_ACCESS or state.startswith("no permissions"):
        advice = (
            "install the udev rules (package android-udev-rules, or a rule for the vendor id), "
            "join the `plugdev` group, log in again and replug"
        )
    elif state in ("authorizing", "connecting"):
        advice = "wait a few seconds and run `bombarda doctor` again"
    else:
        advice = "boot the device into Android with USB debugging on"
    return CheckResult("device", _WARNING, detail, advice)


def _usable_java(java: JavaReport) -> bool:
    return java.major is not None and java.major >= _JAVA_MAJOR


def _java(java: JavaReport) -> CheckResult:
    if java.path is None:
        return CheckResult("java", _WARNING, "not found", _INSTALL_JAVA)
    if java.version is None:
        return CheckResult("java", _WARNING, f"{java.path}: {java.problem}", _INSTALL_JAVA)
    if not _usable_java(java):
        detail = f"{_found(java)} is older than {_JAVA_MAJOR}"
        return CheckResult("java", _WARNING, detail, _INSTALL_JAVA)
    return CheckResult("java", _OK, _found(java))


def _retrace(report: RetraceReport, java_usable: bool) -> CheckResult:
    if report.version is not None:
        if not report.fallback:
            return CheckResult("retrace", _OK, _found(report))
        detail = f"{report.version} from {report.path}, a fallback without the official launcher"
        return CheckResult("retrace", _WARNING, detail, _INSTALL_CMDLINE_TOOLS)
    if report.path is None:
        advice = _INSTALL_CMDLINE_TOOLS
        if not java_usable:
            advice += "; it needs the Java of the java line"
        return CheckResult("retrace", _WARNING, "not found; only --mapping needs it", advice)
    advice = _INSTALL_CMDLINE_TOOLS if java_usable else "it needs Java 17: see the java line"
    return CheckResult("retrace", _WARNING, f"{report.path}: {report.problem}", advice)


def _not_contacted(label: str, provider: str, environ: Mapping[str, str]) -> CheckResult:
    """A line for a model whose server is not on this host: only its key can be looked at."""
    detail = f"{label}: not contacted, the endpoint is not on this host"
    variable = _KEY_VARIABLES.get(provider)
    if variable is None:
        return CheckResult("model", _OK, detail)
    if environ.get(variable):
        return CheckResult("model", _OK, f"{detail}; {variable} is set")
    advice = f"set {variable} to the key of the provider"
    return CheckResult("model", _WARNING, f"{detail}; {variable} is not set", advice)


def _on_this_host(url: str) -> str | None:
    """`url` without credentials and query if its host is this one, else `None`."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    host = parts.hostname or ""
    if parts.scheme not in ("http", "https") or not is_loopback(host):
        return None
    return f"{parts.scheme}://{_authority(host, port)}{parts.path}"


def _ollama_host(value: str) -> str | None:
    """The address in `OLLAMA_HOST`, `[scheme://][host][:port]`, if it is on this host."""
    if not value:
        return None
    try:
        parts = urlsplit(value if "://" in value else f"http://{value}")
        port = parts.port
    except ValueError:
        return None
    host = parts.hostname or "127.0.0.1"
    if host == "0.0.0.0":  # what a server listens on, reached through loopback
        host = "127.0.0.1"
    if parts.scheme not in ("http", "https") or not is_loopback(host):
        return None
    return f"{parts.scheme}://{_authority(host, port or _OLLAMA_PORT)}"


def _authority(host: str, port: int | None) -> str:
    name = f"[{host}]" if ":" in host else host
    return name if port is None else f"{name}:{port}"


def _left(emulator: BombardaEmulator) -> CheckResult:
    serial = emulator.serial
    name = "an emulator that listens on no port yet" if serial is None else serial
    detail = f"orphan: {name} (PID {emulator.pid}), log in {emulator.log_directory}"
    command = f"kill {emulator.pid}" if serial is None else f"adb -s {serial} emu kill"
    advice = f"the session that started it is gone; stop it with `{command}`"
    return CheckResult("emulators", _WARNING, detail, advice)
