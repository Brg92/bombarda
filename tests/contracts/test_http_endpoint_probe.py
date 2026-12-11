# SPDX-License-Identifier: Apache-2.0
"""The HTTP probe honors the contract of `LlmEndpointProbe`, against a server on the loopback."""

import json
import socket
from collections.abc import Iterator

import pytest

from bombarda.domain.ports import LlmEndpointProbe
from bombarda.infrastructure.llm.probe import HttpEndpointProbe
from tests.contracts.llm_endpoint_probe import MODELS, LlmEndpointProbeContract
from tests.fakes.http_server import Answer, model_server


class TestHttpEndpointProbe(LlmEndpointProbeContract):
    @pytest.fixture
    def server(self) -> Iterator[str]:
        body = json.dumps({"models": [{"name": name} for name in MODELS]}).encode()
        with model_server() as server:
            server.answers["/api/tags"] = Answer(body=body)
            yield server.url

    @pytest.fixture
    def silent(self) -> str:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            return f"http://127.0.0.1:{probe.getsockname()[1]}"

    @pytest.fixture
    def probe(self) -> LlmEndpointProbe:
        return HttpEndpointProbe()
