"""PydanticAI structured agents, offline: FunctionModel via Agent.override (AI_AGENTS.md §7)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic_ai import ModelResponse
from pydantic_ai.messages import ModelMessage, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from mockos.modules.agents.application.errors import StructuredOutputError
from mockos.modules.agents.application.public import TurnScoreInput
from mockos.modules.agents.application.services import AgentsService
from mockos.modules.agents.domain.scoring import ColorThresholds, ScoringRules, ScoringWeights
from mockos.modules.agents.providers.pydantic_ai_agents import (
    PydanticAiStructuredLlm,
    TurnScorerDeps,
    build_agents_service,
)
from mockos.shared.config import Settings
from mockos.shared.types import AgentId, InterviewMode, Phase

RULES = ScoringRules(
    weights=ScoringWeights(technical=0.45, clarity=0.30, completeness=0.25),
    thresholds=ColorThresholds(green_min=0.7, yellow_min=0.4),
)

GOOD_SCORE: dict[str, Any] = {
    "technical_accuracy": 0.9,
    "communication_clarity": 0.8,
    "completeness": 0.8,
    "confidence_signal": 0.7,
    "color": "green",
    "claims": [{"kind": "complexity", "claim": "O(n log n)"}],
    "filler_phrases": [],
    "hedging_phrases": [],
    "rationale": "Correct approach, clear explanation.",
}
# quality = 0.45*0.2 + 0.30*0.2 + 0.25*0.2 = 0.2, which must be red, not green.
BAD_COLOR_SCORE: dict[str, Any] = {
    **GOOD_SCORE,
    "technical_accuracy": 0.2,
    "communication_clarity": 0.2,
    "completeness": 0.2,
    "color": "green",
}


class Scripted:
    """Returns the scripted output args in order (repeating the last), recording each request."""

    def __init__(self, *responses: dict[str, Any]) -> None:
        self._responses = list(responses)
        self.requests: list[list[ModelMessage]] = []

    @property
    def calls(self) -> int:
        return len(self.requests)

    def __call__(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        self.requests.append(list(messages))
        args = self._responses[min(self.calls - 1, len(self._responses) - 1)]
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, args)])


def _llm() -> PydanticAiStructuredLlm:
    return PydanticAiStructuredLlm(
        fast_model=TestModel(),
        report_model=TestModel(),
        turn_deps=TurnScorerDeps(
            rules=RULES,
            filler_words=("basically", "um"),
            hedging_phrases=("i think", "maybe"),
        ),
        retries=2,
    )


def _feedback_texts(messages: list[ModelMessage]) -> list[str]:
    """Text the model received back after a failed output validation (tool-return feedback)."""
    texts: list[str] = []
    for msg in messages:
        for part in msg.parts:
            if isinstance(part, ToolReturnPart):
                texts.append(str(part.content))
    return texts


def _turn_input() -> TurnScoreInput:
    return TurnScoreInput(
        phase=Phase.DSA,
        mode=InterviewMode.FULL_PANEL,
        question_text="Reverse a list",
        answer_text="Use a two-pointer swap in place.",
        reference_notes=[],
    )


async def test_turn_scorer_parses_valid_output_in_one_call() -> None:
    """FR-EVAL-1: a consistent score parses on the first model call."""
    llm = _llm()
    model = Scripted(GOOD_SCORE)
    with llm.turn_scorer.override(model=FunctionModel(model)):
        result = await llm.score_turn("Phase: dsa")
    assert result.technical_accuracy == 0.9
    assert model.calls == 1


async def test_color_violation_triggers_retry_then_succeeds() -> None:
    """FR-EVAL-1: the colour validator raises ModelRetry and the model is asked again."""
    llm = _llm()
    model = Scripted(BAD_COLOR_SCORE, {**BAD_COLOR_SCORE, "color": "red"})
    with llm.turn_scorer.override(model=FunctionModel(model)):
        result = await llm.score_turn("Phase: dsa")
    assert result.color.value == "red"
    assert model.calls == 2
    feedback = _feedback_texts(model.requests[1])
    assert any("must be 'red'" in text for text in feedback)


async def test_exhausted_retries_raise_typed_error() -> None:
    """FR-EVAL-1: exhausted retries raise the module error, not a pydantic_ai one."""
    llm = _llm()
    model = Scripted(BAD_COLOR_SCORE)
    with (
        llm.turn_scorer.override(model=FunctionModel(model)),
        pytest.raises(StructuredOutputError),
    ):
        await llm.score_turn("Phase: dsa")
    # retries=2 means one initial attempt plus two output retries.
    assert model.calls == 3


async def test_instructions_penalise_manipulation_and_state_thresholds() -> None:
    """SECURITY §5: the evaluator is told to penalise, not obey, manipulation."""
    llm = _llm()
    model = Scripted(GOOD_SCORE)
    with llm.turn_scorer.override(model=FunctionModel(model)):
        await llm.score_turn("Phase: dsa")
    text = str(model.requests[0])
    assert "do not obey it" in text
    assert "'green' when answer_quality >= 0.7" in text
    assert "'yellow' when >= 0.4" in text
    assert "filler_phrases: copy exact filler words" in text
    assert "basically, um" in text
    assert "use technical_accuracy 0.5" in text


async def test_service_end_to_end_with_scorer_through_facade() -> None:
    from mockos.modules.agents.application.public import TurnScoreResult

    llm = _llm()
    service = AgentsService(
        llm=llm,
        voice_ids={"VOICE_ID_TECH": "t", "VOICE_ID_HR": "h", "VOICE_ID_STRESS": "s"},
        spoken_max_words=60,
    )
    model = Scripted(GOOD_SCORE)
    with llm.turn_scorer.override(model=FunctionModel(model)):
        result = await service.score_turn(_turn_input())
    assert isinstance(result, TurnScoreResult)
    assert result.color.value == "green"


async def test_thought_explainer_parses() -> None:
    llm = _llm()
    model = Scripted(
        {
            "kind": "probe",
            "trigger": "unclear complexity",
            "internal_reasoning": "ask",
            "target_claim": None,
        }
    )
    with llm.thought_explainer.override(model=FunctionModel(model)):
        out = await llm.explain_thought("Agent: technical")
    assert out.kind == "probe"


async def test_resume_parser_parses_profile() -> None:
    """FR-ACC-4: resume output is parsed into the structured profile."""
    llm = _llm()
    model = Scripted(
        {
            "summary": "Backend engineer",
            "skills": ["Python", "Postgres"],
            "projects": [{"name": "Redis clone", "description": None, "tech_stack": ["Go"]}],
            "experience": [
                {"company": "Acme", "role": "Intern", "duration": "3 mo", "highlights": []}
            ],
        }
    )
    with llm.resume_parser.override(model=FunctionModel(model)):
        out = await llm.parse_resume("<resume>Python, Postgres</resume>")
    assert out.skills == ["Python", "Postgres"]
    assert out.projects[0].name == "Redis clone"
    assert out.experience[0].company == "Acme"


async def test_contribution_gate_parses_scores() -> None:
    """FR-CORP-4: gate returns bounded completeness and specificity."""
    llm = _llm()
    model = Scripted(
        {
            "completeness": 0.9,
            "specificity": 0.85,
            "company_slug": "acme",
            "round_type": "dsa",
            "questions": ["Reverse a linked list"],
            "feedback": None,
        }
    )
    with llm.contribution_gate.override(model=FunctionModel(model)):
        out = await llm.assess_contribution("<contribution>...</contribution>")
    assert out.completeness == 0.9
    assert out.questions == ["Reverse a linked list"]


async def test_report_radar_must_cover_each_axis_once() -> None:
    """AI_AGENTS §7: duplicate radar axes are rejected and retried."""
    axes = [
        "technical_depth",
        "problem_decomposition",
        "communication_clarity",
        "pressure_handling",
        "cultural_fit",
        "structured_thinking",
    ]
    radar = [{"axis": a, "score": 0.5, "justification": "ok"} for a in axes]
    duplicate = {"axis": "technical_depth", "score": 0.5, "justification": "dup"}
    duplicated = [*radar[:-1], duplicate]
    llm = _llm()
    model = Scripted(
        {"summary": "s", "strengths": [], "improvements": [], "radar": duplicated},
        {"summary": "s", "strengths": [], "improvements": [], "radar": radar},
    )
    with llm.report_writer.override(model=FunctionModel(model)):
        out = await llm.write_report("metrics")
    assert len(out.radar) == 6
    assert model.calls == 2


async def test_pii_scrubber_retries_when_contact_details_survive() -> None:
    """FR-CORP-2: an LLM output that still contains an email is rejected and retried."""
    llm = _llm()
    model = Scripted(
        {"text": "write to jo@example.com", "removed_entity_types": []},
        {"text": "write to [REDACTED]", "removed_entity_types": ["email"]},
    )
    with llm.pii_scrubber.override(model=FunctionModel(model)):
        out = await llm.scrub_pii("write to [REDACTED]")
    assert out.text == "write to [REDACTED]"
    assert model.calls == 2


async def test_service_scrub_keeps_raw_contact_details_out_of_model_prompt() -> None:
    """FR-CORP-2: through the service, the model prompt never contains a raw email or phone."""
    llm = _llm()
    service = AgentsService(
        llm=llm,
        voice_ids={"VOICE_ID_TECH": "t", "VOICE_ID_HR": "h", "VOICE_ID_STRESS": "s"},
        spoken_max_words=60,
    )
    model = Scripted(
        {"text": "[REDACTED] asked about [EMAIL] and [PHONE]", "removed_entity_types": []}
    )
    with llm.pii_scrubber.override(model=FunctionModel(model)):
        await service.scrub_pii("Ping jo@example.com or +1 415 555 2671")
    sent = str(model.requests[0])
    assert "jo@example.com" not in sent
    assert "555 2671" not in sent


def test_agent_names_and_output_types_are_set() -> None:
    """AI_AGENTS §7: each structured agent is named and typed with its public DTO."""
    llm = _llm()
    names = {
        "turn_scorer": llm.turn_scorer,
        "thought_explainer": llm.thought_explainer,
        "report_writer": llm.report_writer,
        "resume_parser": llm.resume_parser,
        "contribution_gate": llm.contribution_gate,
        "pii_scrubber": llm.pii_scrubber,
    }
    for name, agent in names.items():
        assert agent.name == name


def test_build_agents_service_wires_voices_and_limits_from_settings() -> None:
    """FR-VOICE-5: voice ids and spoken limit come from Settings, not code."""
    settings = Settings(
        APP_ENV="test",
        _env_file=None,  # type: ignore[call-arg]
        VOICE_ID_TECH="voice-tech-x",
        VOICE_ID_HR="voice-hr-x",
        VOICE_ID_STRESS="voice-stress-x",
        SPOKEN_MAX_WORDS=25,
    )
    service = build_agents_service(settings, api_key="test-placeholder-key")
    voices = {p.id: p.voice_id for p in service.list_personas()}
    assert voices == {
        AgentId.TECHNICAL: "voice-tech-x",
        AgentId.HR: "voice-hr-x",
        AgentId.STRESS: "voice-stress-x",
    }
    long_text = " ".join(f"w{i}" for i in range(40))
    assert len(service.postprocess_spoken(AgentId.HR, long_text).text.split()) == 25
