# SPDX-License-Identifier: Apache-2.0
"""The fake probe honors the contract of `LlmEndpointProbe`."""

import pytest

from bombarda.domain.ports import LlmEndpointProbe
from tests.contracts.llm_endpoint_probe import MODELS, LlmEndpointProbeContract
from tests.fakes.llm import FakeLlmEndpointProbe

_SERVER = "http://127.0.0.1:11434"


class TestFakeLlmEndpointProbe(LlmEndpointProbeContract):
    @pytest.fixture
    def server(self) -> str:
        return _SERVER

    @pytest.fixture
    def silent(self) -> str:
        return "http://127.0.0.1:1"

    @pytest.fixture
    def probe(self) -> LlmEndpointProbe:
        return FakeLlmEndpointProbe({_SERVER: MODELS})
