"""Shared harness for agents evals (docs/TESTING.md §2).

Keys come only from the environment (``OPENAI_API_KEY``). Without a key every eval skips,
so ``pytest -m evals`` never fails for a missing secret. Spoken lines use the same OpenAI
chat-completions path as production (``LLM_MODEL_SPOKEN``); structured steps use the real
``AgentsService``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import pytest
from openai import AsyncOpenAI
from openai.types.chat import ChatCompletionMessageParam
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from mockos.modules.agents.application.public import ChatMessage, PromptContext
from mockos.modules.agents.application.services import AgentsService
from mockos.modules.agents.providers.pydantic_ai_agents import build_agents_service
from mockos.shared.config import Settings
from mockos.shared.types import AgentId

# Returns the RAW model line (before guardrails) so tests can judge what the model produced.
Speak = Callable[[AgentId, PromptContext, list[ChatMessage]], Awaitable[str]]
Classify = Callable[[str], Awaitable[AgentId]]


@pytest.fixture(scope="session")
def live_settings() -> Settings:
    return Settings()


@pytest.fixture(scope="session")
def api_key(live_settings: Settings) -> str:
    if live_settings.OPENAI_API_KEY is None:
        pytest.skip("OPENAI_API_KEY not set")
    return live_settings.OPENAI_API_KEY.get_secret_value()


@pytest.fixture
def agents_service(live_settings: Settings, api_key: str) -> AgentsService:
    return build_agents_service(live_settings, api_key=api_key)


@pytest.fixture
def speak(live_settings: Settings, api_key: str, agents_service: AgentsService) -> Speak:
    client = AsyncOpenAI(api_key=api_key)

    async def _speak(agent: AgentId, ctx: PromptContext, history: list[ChatMessage]) -> str:
        messages: list[ChatCompletionMessageParam] = [
            {"role": "system", "content": agents_service.build_system_prompt(ctx)}
        ]
        for m in history:
            if m.role == "user":
                messages.append({"role": "user", "content": m.content})
            elif m.role == "assistant":
                messages.append({"role": "assistant", "content": m.content})
        response = await client.chat.completions.create(
            model=live_settings.LLM_MODEL_SPOKEN, messages=messages
        )
        return response.choices[0].message.content or ""

    return _speak


@pytest.fixture
def classify(live_settings: Settings, api_key: str) -> Classify:
    """LLM judge: which panelist produced this line (structured, FAST model)."""
    judge: Agent[None, AgentId] = Agent(
        OpenAIChatModel(live_settings.LLM_MODEL_FAST, provider=OpenAIProvider(api_key=api_key)),
        output_type=AgentId,
        instructions=(
            "Classify which interview panelist wrote the line: technical (DSA, system design, "
            "code, complexity), hr (culture, STAR, motivation, behaviour) or stress (challenges "
            "and pressure on confident answers). Answer with the id only."
        ),
    )

    async def _classify(line: str) -> AgentId:
        result = await judge.run(line)
        return result.output

    return _classify
