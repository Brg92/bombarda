# SPDX-License-Identifier: Apache-2.0
"""What `HttpEndpointProbe` sends and accepts (ADR-0038)."""

import socket
from collections.abc import Iterator
from typing import NoReturn

import pytest

from bombarda.domain.errors import PortError
from bombarda.infrastructure.llm.probe import HttpEndpointProbe
from tests.fakes.http_server import Answer, ModelServer, model_server

pytestmark = pytest.mark.asyncio


@pytest.fixture
def server() -> Iterator[ModelServer]:
    with model_server() as running:
        yield running


async def test_sends_one_get_and_nothing_else(server: ModelServer) -> None:
    server.answers["/v1/models"] = Answer(body=b"{}")

    assert await HttpEndpointProbe().http_status(f"{server.url}/v1/models") == 200
    assert server.requests == [("GET", "/v1/models")]


@pytest.mark.parametrize("status", [401, 404, 500])
async def test_returns_the_status_of_an_error(server: ModelServer, status: int) -> None:
    server.answers["/v1/models"] = Answer(status)

    assert await HttpEndpointProbe().http_status(f"{server.url}/v1/models") == status


async def test_does_not_follow_a_redirect(server: ModelServer) -> None:
    server.answers["/v1/models"] = Answer(302, location=f"{server.url}/elsewhere")

    assert await HttpEndpointProbe().http_status(f"{server.url}/v1/models") == 302
    assert server.requests == [("GET", "/v1/models")]


async def test_does_not_use_the_proxy_of_the_environment(
    server: ModelServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://192.0.2.1:3128")
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    server.answers["/v1/models"] = Answer()

    assert await HttpEndpointProbe(timeout=1.0).http_status(f"{server.url}/v1/models") == 200


async def test_asks_for_the_tags_under_the_base_url(server: ModelServer) -> None:
    server.answers["/ollama/api/tags"] = Answer(body=b'{"models": []}')

    assert await HttpEndpointProbe().ollama_models(f"{server.url}/ollama/") == ()


async def test_skips_a_model_without_a_name(server: ModelServer) -> None:
    body = b'{"models": [{"name": "a:1"}, {}, {"name": ""}, {"name": 3}, "b"]}'
    server.answers["/api/tags"] = Answer(body=body)

    assert await HttpEndpointProbe().ollama_models(server.url) == ("a:1",)


@pytest.mark.parametrize(
    "body", [b"<html>", b"[]", b'{"models": 3}', b"{}", b"[" * 100_000, b"\xff\xfe\x00"]
)
async def test_what_is_not_ollama_is_a_port_error(server: ModelServer, body: bytes) -> None:
    server.answers["/api/tags"] = Answer(body=body)

    with pytest.raises(PortError, match="as Ollama does"):
        await HttpEndpointProbe().ollama_models(server.url)


async def test_tags_that_are_not_found_are_a_port_error(server: ModelServer) -> None:
    with pytest.raises(PortError, match="answers HTTP 404"):
        await HttpEndpointProbe().ollama_models(server.url)


async def test_a_server_that_does_not_reply_in_time_is_a_port_error(server: ModelServer) -> None:
    server.silent = True

    with pytest.raises(PortError, match="does not answer: timed out"):
        await HttpEndpointProbe(timeout=0.1).http_status(f"{server.url}/v1/models")


@pytest.mark.parametrize(
    "url", ["http://192.0.2.1", "ftp://127.0.0.1", "file:///etc/hosts", "http://127.0.0.1:x"]
)
async def test_opens_no_socket_for_what_it_refuses(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    def refused(*args: object) -> NoReturn:
        raise AssertionError("a connection was opened")

    monkeypatch.setattr(socket.socket, "connect", refused)

    with pytest.raises(PortError):
        await HttpEndpointProbe().http_status(url)
