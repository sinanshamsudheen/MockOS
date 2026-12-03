"""agents public facade: the ONLY thing other modules may import from agents.

Two kinds of LLM work (AI_AGENTS.md §1): spoken turns stream through Pipecat in ``voice``
(this module only supplies personas, prompts and output guardrails); structured tasks run
here as PydanticAI agents with validated outputs.
"""

from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from mockos.shared.types import AgentId, AnswerColor, Branch, InterviewMode, Phase, Pose


class _Dto(BaseModel):
    model_config = ConfigDict(frozen=True)


# --- personas & prompts ----------------------------------------------------------------


class PersonaInfo(_Dto):
    id: AgentId
    display_name: str
    role_title: str
    allowed_poses: list[Pose]
    default_pose: Pose
    can_interrupt: bool
    voice_id: str  # resolved from Settings via the persona's voice_setting_key


class PromptContext(_Dto):
    agent: AgentId
    mode: InterviewMode
    company_name: str | None
    branch: Branch
    panel_size: int
    phase: Phase
    phase_time_left_ms: int
    phase_goal: str
    candidate_profile: str | None = None  # wrapped in <resume> as data
    rag_snippets: list[str] = Field(default_factory=list)  # <= 3
    code_result_block: str | None = None  # <code_result> block


class Turn(_Dto):
    speaker: Literal["candidate", "technical", "hr", "stress"]
    text: str


class ChatMessage(_Dto):
    role: Literal["system", "user", "assistant"]
    content: str


class SpokenOutput(_Dto):
    text: str  # markdown/handoff stripped, capped at SPOKEN_MAX_WORDS
    handoff_to: AgentId | None = None
    blocked: bool = False  # stress deny-list hit: cancel and regenerate stricter


# --- structured tasks (PydanticAI) -----------------------------------------------------


class TechnicalClaim(_Dto):
    kind: Literal["complexity", "correctness", "fact", "other"]
    claim: str


class TurnScoreInput(_Dto):
    phase: Phase
    mode: InterviewMode
    question_text: str | None
    answer_text: str  # wrapped in <candidate> as data
    reference_notes: list[str] = Field(default_factory=list)


class TurnScoreResult(_Dto):
    technical_accuracy: float = Field(ge=0, le=1)
    communication_clarity: float = Field(ge=0, le=1)
    completeness: float = Field(ge=0, le=1)
    confidence_signal: float = Field(ge=0, le=1)
    color: AnswerColor
    claims: list[TechnicalClaim] = Field(default_factory=list)
    filler_phrases: list[str] = Field(default_factory=list)
    hedging_phrases: list[str] = Field(default_factory=list)
    rationale: str = Field(max_length=400)


class ThoughtExplainInput(_Dto):
    agent: AgentId
    agent_text: str
    phase: Phase
    recent_transcript: str


class ThoughtExplanation(_Dto):
    kind: Literal["pivot", "probe", "code_followup", "observation"]
    trigger: str
    internal_reasoning: str = Field(max_length=300)
    target_claim: str | None = None


class RadarScore(_Dto):
    axis: Literal[
        "technical_depth",
        "problem_decomposition",
        "communication_clarity",
        "pressure_handling",
        "cultural_fit",
        "structured_thinking",
    ]
    score: float = Field(ge=0, le=1)
    justification: str


class ReportWriterInput(_Dto):
    mode: InterviewMode
    company_name: str | None
    metrics_summary: str
    transcript_summary: str  # candidate text wrapped as data


class ReportNarrativeResult(_Dto):
    summary: str
    strengths: list[str]
    improvements: list[str]
    radar: list[RadarScore]


class ProjectInfo(_Dto):
    name: str
    description: str | None = None
    tech_stack: list[str] = Field(default_factory=list)


class ExperienceInfo(_Dto):
    company: str
    role: str | None = None
    duration: str | None = None
    highlights: list[str] = Field(default_factory=list)


class CandidateProfileResult(_Dto):
    summary: str | None = None
    skills: list[str] = Field(default_factory=list)
    projects: list[ProjectInfo] = Field(default_factory=list)
    experience: list[ExperienceInfo] = Field(default_factory=list)


class ContributionAssessmentResult(_Dto):
    completeness: float = Field(ge=0, le=1)
    specificity: float = Field(ge=0, le=1)
    company_slug: str | None = None
    round_type: str | None = None
    questions: list[str] = Field(default_factory=list)
    feedback: str | None = None


class ScrubbedText(_Dto):
    text: str
    removed_entity_types: list[str] = Field(default_factory=list)


class AgentsFacade(Protocol):
    # personas / prompts (pure, sync)
    def get_persona(self, agent: AgentId) -> PersonaInfo: ...

    def list_personas(self) -> list[PersonaInfo]: ...

    def build_system_prompt(self, ctx: PromptContext) -> str: ...

    def build_history(self, turns: list[Turn]) -> list[ChatMessage]:
        """Speaker-labelled shared transcript; candidate text wrapped in <candidate>."""
        ...

    def postprocess_spoken(self, agent: AgentId, text: str) -> SpokenOutput: ...

    # structured tasks (async, PydanticAI, model names from Settings)
    async def score_turn(self, data: TurnScoreInput) -> TurnScoreResult: ...

    async def explain_thought(self, data: ThoughtExplainInput) -> ThoughtExplanation: ...

    async def write_report(self, data: ReportWriterInput) -> ReportNarrativeResult: ...

    async def parse_resume(self, resume_text: str) -> CandidateProfileResult: ...

    async def assess_contribution(
        self, raw_text: str, company_hint: str | None, round_hint: str | None
    ) -> ContributionAssessmentResult: ...

    async def scrub_pii(self, text: str) -> ScrubbedText: ...
