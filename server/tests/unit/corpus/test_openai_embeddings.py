"""RAG.md §3: embeddings via the OpenAI SDK with tenacity retries.

The SDK in use sends requests through ``httpx2``, which respx does not patch, so these tests
inject an ``httpx2.MockTransport`` through the SDK's ``http_client`` hook. No network, no keys.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx2
import pytest
from openai import AsyncOpenAI, BadRequestError

from mockos.modules.corpus.providers.openai_embeddings import OpenAIEmbedder

BASE = "https://api.openai.test/v1"


def _client(handler: Callable[[httpx2.Request], httpx2.Response]) -> AsyncOpenAI:
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    # max_retries=0: tenacity inside OpenAIEmbedder is the only retry layer.
    return AsyncOpenAI(api_key="test-key", base_url=BASE, max_retries=0, http_client=http)


def _ok(vectors: list[list[float]], order: list[int]) -> httpx2.Response:
    body = {
        "object": "list",
        "model": "text-embedding-3-small",
        "usage": {"prompt_tokens": 1, "total_tokens": 1},
        "data": [{"object": "embedding", "index": i, "embedding": vectors[i]} for i in order],
    }
    return httpx2.Response(200, json=body)


async def test_embeddings_are_returned_in_input_order_and_send_settings() -> None:
    """RAG.md §3: results follow the API ``index``; model and dimensions come from Settings."""
    sent: list[dict[str, object]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(request.content))
        return _ok([[0.1], [0.2]], order=[1, 0])

    embedder = OpenAIEmbedder(_client(handler), model="text-embedding-3-small", dimensions=1)
    assert await embedder.embed(["first", "second"]) == [[0.1], [0.2]]
    assert sent[0]["model"] == "text-embedding-3-small"
    assert sent[0]["dimensions"] == 1
    assert sent[0]["input"] == ["first", "second"]


async def test_transient_errors_are_retried_then_succeed() -> None:
    """RAG.md §3: 429 and 5xx are retried with tenacity; the caller sees one result."""
    responses = iter(
        [
            httpx2.Response(429, json={"error": {"message": "slow down", "type": "rate"}}),
            httpx2.Response(500, json={"error": {"message": "boom", "type": "server"}}),
            _ok([[0.5]], order=[0]),
        ]
    )
    calls = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        return next(responses)

    embedder = OpenAIEmbedder(_client(handler), model="m", dimensions=1, max_attempts=3)
    assert await embedder.embed(["only"]) == [[0.5]]
    assert calls == 3


async def test_non_transient_error_is_not_retried() -> None:
    calls = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        return httpx2.Response(400, json={"error": {"message": "bad", "type": "x"}})

    embedder = OpenAIEmbedder(_client(handler), model="m", dimensions=1, max_attempts=3)
    with pytest.raises(BadRequestError):
        await embedder.embed(["x"])
    assert calls == 1


async def test_empty_input_makes_no_call() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:  # pragma: no cover - never called
        raise AssertionError("no request expected")

    embedder = OpenAIEmbedder(_client(handler), model="m", dimensions=1)
    assert await embedder.embed([]) == []
