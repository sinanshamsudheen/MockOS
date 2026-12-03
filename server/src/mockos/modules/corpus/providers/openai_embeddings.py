"""OpenAI embeddings behind the ``Embedder`` port (RAG.md §3). Model and width
come from Settings."""

from __future__ import annotations

from collections.abc import Sequence

import openai
from openai import AsyncOpenAI
from openai.types import CreateEmbeddingResponse
from tenacity import AsyncRetrying, retry_if_exception_type, stop_after_attempt, wait_exponential

_TRANSIENT = (
    openai.APIConnectionError,
    openai.APITimeoutError,
    openai.RateLimitError,
    openai.InternalServerError,
)


class OpenAIEmbedder:
    def __init__(
        self,
        client: AsyncOpenAI,
        *,
        model: str,
        dimensions: int,
        max_attempts: int = 3,
    ) -> None:
        # The client must be built with max_retries=0: tenacity below is the only retry layer.
        self._client = client
        self._model = model
        self._dimensions = dimensions
        self._max_attempts = max_attempts

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        retrying = AsyncRetrying(
            retry=retry_if_exception_type(_TRANSIENT),
            stop=stop_after_attempt(self._max_attempts),
            wait=wait_exponential(multiplier=0.5, max=8),
            reraise=True,
        )
        response = await retrying(self._create, list(texts))
        ordered = sorted(response.data, key=lambda item: item.index)
        return [list(item.embedding) for item in ordered]

    async def _create(self, texts: list[str]) -> CreateEmbeddingResponse:
        return await self._client.embeddings.create(
            model=self._model,
            input=texts,
            dimensions=self._dimensions,
        )
