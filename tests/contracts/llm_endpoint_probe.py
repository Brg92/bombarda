# SPDX-License-Identifier: Apache-2.0
"""The contract of `LlmEndpointProbe`."""

from abc import ABC, abstractmethod

import pytest

from bombarda.domain.errors import PortError
from bombarda.domain.ports import LlmEndpointProbe

MODELS = ("qwen2.5:7b", "qwen3-vl:4b")


@pytest.mark.asyncio
class LlmEndpointProbeContract(ABC):
    @pytest.fixture
    @abstractmethod
    def server(self) -> str:
        """The base URL of an Ollama server on this host that lists `MODELS`."""

    @pytest.fixture
    @abstractmethod
    def silent(self) -> str:
        """A base URL of this host where nothing listens."""

    @pytest.fixture
    @abstractmethod
    def probe(self) -> LlmEndpointProbe: ...

    async def test_lists_the_models_of_an_ollama_server(
        self, probe: LlmEndpointProbe, server: str
    ) -> None:
        assert tuple(await probe.ollama_models(server)) == MODELS

    async def test_a_server_that_does_not_answer_is_a_port_error(
        self, probe: LlmEndpointProbe, silent: str
    ) -> None:
        with pytest.raises(PortError):
            await probe.ollama_models(silent)
        with pytest.raises(PortError):
            await probe.http_status(f"{silent}/v1/models")

    @pytest.mark.parametrize(
        "url",
        [
            "http://192.0.2.1:11434",
            "https://api.example.test",
            "http://user:secret@127.0.0.1:11434",
            "http://127.0.0.1:11434/?key=secret",
        ],
    )
    async def test_refuses_another_host_and_a_url_with_credentials(
        self, probe: LlmEndpointProbe, url: str
    ) -> None:
        with pytest.raises(PortError) as refused:
            await probe.http_status(url)
        with pytest.raises(PortError):
            await probe.ollama_models(url)
        assert "secret" not in str(refused.value)
