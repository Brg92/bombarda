# SPDX-License-Identifier: Apache-2.0
"""Ask a model server on this host what it serves, with no prompt sent (ADR-0039).

Nothing leaves the host: only a loopback address is accepted, the proxy of the environment is not
used, and a redirect is an answer rather than a new request.
"""

import asyncio
import json
import urllib.error
import urllib.request
from collections.abc import Sequence
from http.client import HTTPException, HTTPMessage
from typing import IO, cast
from urllib.parse import urlsplit

from bombarda.domain.errors import PortError
from bombarda.domain.hosts import is_loopback
from bombarda.domain.ports import LlmEndpointProbe

# Far more than the list of the models of a host takes.
_BODY_BYTES = 1 << 20


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> None:
        return None


class HttpEndpointProbe(LlmEndpointProbe):
    def __init__(self, timeout: float = 3.0) -> None:
        self._timeout = timeout

    async def ollama_models(self, base_url: str) -> Sequence[str]:
        url = f"{base_url.rstrip('/')}/api/tags"
        status, body = await asyncio.to_thread(self._get, url)
        if status != 200:
            raise PortError(f"{url} answers HTTP {status}")
        try:
            return _model_names(body)
        except (ValueError, RecursionError) as error:
            raise PortError(f"{url} does not answer as Ollama does") from error

    async def http_status(self, url: str) -> int:
        status, _ = await asyncio.to_thread(self._get, url)
        return status

    def _get(self, url: str) -> tuple[int, bytes]:
        _check(url)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        try:
            with opener.open(url, timeout=self._timeout) as response:
                return response.status, response.read(_BODY_BYTES)
        except urllib.error.HTTPError as error:
            error.close()
            return error.code, b""
        except (OSError, HTTPException, ValueError) as error:
            reason = error.reason if isinstance(error, urllib.error.URLError) else error
            raise PortError(f"{url} does not answer: {reason}") from error


def _check(url: str) -> None:
    """Refuse what could leave this host or carry a credential. No message repeats the URL."""
    try:
        parts = urlsplit(url)
        _ = parts.port  # raises on a port that is not a number from 0 to 65535
    except ValueError as error:
        raise PortError("the URL of a model server cannot be read") from error
    if parts.scheme not in ("http", "https") or not is_loopback(parts.hostname or ""):
        raise PortError("only a model server on this host is contacted")
    if "@" in parts.netloc or parts.query or parts.fragment:
        raise PortError("a model server is asked with no credentials and no query")


def _model_names(body: bytes) -> tuple[str, ...]:
    """The names in `{"models": [{"name": "..."}]}`."""
    answer: object = json.loads(body)
    models = cast("dict[str, object]", answer).get("models") if isinstance(answer, dict) else None
    if not isinstance(models, list):
        raise ValueError("no list of models")
    names: list[str] = []
    for model in cast("list[object]", models):
        name = cast("dict[str, object]", model).get("name") if isinstance(model, dict) else None
        if isinstance(name, str) and name:
            names.append(name)
    return tuple(names)
