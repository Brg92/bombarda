# SPDX-License-Identifier: Apache-2.0
"""Model servers described by what they answer."""

from collections.abc import Mapping, Sequence
from urllib.parse import urlsplit

from bombarda.domain.errors import PortError
from bombarda.domain.hosts import is_loopback
from bombarda.domain.ports import LlmEndpointProbe


class FakeLlmEndpointProbe(LlmEndpointProbe):
    """Servers by URL; any other URL of this host does not answer."""

    def __init__(
        self,
        ollama: Mapping[str, Sequence[str]] | None = None,
        statuses: Mapping[str, int] | None = None,
    ) -> None:
        self._ollama = dict(ollama or {})
        self._statuses = dict(statuses or {})
        self.requested: list[str] = []

    async def ollama_models(self, base_url: str) -> Sequence[str]:
        self._request(base_url)
        if base_url not in self._ollama:
            raise PortError(f"{base_url} does not answer")
        return self._ollama[base_url]

    async def http_status(self, url: str) -> int:
        self._request(url)
        if url not in self._statuses:
            raise PortError(f"{url} does not answer")
        return self._statuses[url]

    def _request(self, url: str) -> None:
        parts = urlsplit(url)
        if not is_loopback(parts.hostname or "") or "@" in parts.netloc or parts.query:
            raise PortError("only a model server on this host is contacted")
        self.requested.append(url)
