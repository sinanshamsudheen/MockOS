"""AgentsService: the concrete ``AgentsFacade``.

Pure parts (personas, prompts, guardrails, PII pre-pass) run in ``domain``; structured calls go
through the injected ``StructuredLlm`` port. Settings-derived values arrive via the constructor.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from mockos.modules.agents.application.ports import StructuredLlm
from mockos.modules.agents.application.public import (
    CandidateProfileResult,
    ChatMessage,
    ContributionAssessmentResult,
    PersonaInfo,
    PromptContext,
    ReportNarrativeResult,
    ReportWriterInput,
    ScrubbedText,
    SpokenOutput,
    ThoughtExplainInput,
    ThoughtExplanation,
    Turn,
    TurnScoreInput,
    TurnScoreResult,
)
from mockos.modules.agents.domain.guardrails import compile_stress_deny_list, postprocess_spoken
from mockos.modules.agents.domain.personas import Persona, get_persona
from mockos.modules.agents.domain.pii import redact_contact_details
from mockos.modules.agents.domain.prompts import (
    PromptInputs,
    build_system_prompt,
    render_contribution_input,
    render_history,
    render_report_input,
    render_resume_input,
    render_scrub_input,
    render_thought_input,
    render_turn_score_input,
)
from mockos.shared.types import AgentId, Speaker


class AgentsService:
    def __init__(
        self,
        *,
        llm: StructuredLlm,
        voice_ids: Mapping[str, str],
        spoken_max_words: int,
        extra_stress_deny_patterns: Sequence[str] = (),
    ) -> None:
        """``voice_ids`` is keyed by ``Persona.voice_setting_key`` (e.g. ``VOICE_ID_TECH``).

        ``extra_stress_deny_patterns`` extends the built-in Stress Tester deny-list (for example
        a slur list supplied from outside the source tree).
        """
        self._llm = llm
        self._voice_ids = dict(voice_ids)
        self._spoken_max_words = spoken_max_words
        self._deny = compile_stress_deny_list(extra_stress_deny_patterns)

    # --- personas & prompts ------------------------------------------------------------

    def _persona_info(self, persona: Persona) -> PersonaInfo:
        return PersonaInfo(
            id=persona.id,
            display_name=persona.display_name,
            role_title=persona.role_title,
            allowed_poses=list(persona.allowed_poses),
            default_pose=persona.default_pose,
            can_interrupt=persona.can_interrupt,
            voice_id=self._voice_ids[persona.voice_setting_key],
        )

    def get_persona(self, agent: AgentId) -> PersonaInfo:
        return self._persona_info(get_persona(agent))

    def list_personas(self) -> list[PersonaInfo]:
        return [self._persona_info(get_persona(agent)) for agent in AgentId]

    def build_system_prompt(self, ctx: PromptContext) -> str:
        inputs = PromptInputs(
            company_name=ctx.company_name,
            branch=ctx.branch,
            mode=ctx.mode,
            panel_size=ctx.panel_size,
            phase=ctx.phase,
            phase_time_left_ms=ctx.phase_time_left_ms,
            phase_goal=ctx.phase_goal,
            candidate_profile=ctx.candidate_profile,
            rag_snippets=tuple(ctx.rag_snippets),
            code_result_block=ctx.code_result_block,
        )
        return build_system_prompt(get_persona(ctx.agent), inputs)

    def build_history(self, turns: list[Turn]) -> list[ChatMessage]:
        pairs = render_history([(Speaker(t.speaker), t.text) for t in turns])
        return [ChatMessage(role=role, content=content) for role, content in pairs]

    def postprocess_spoken(self, agent: AgentId, text: str) -> SpokenOutput:
        result = postprocess_spoken(agent, text, max_words=self._spoken_max_words, deny=self._deny)
        return SpokenOutput(text=result.text, handoff_to=result.handoff_to, blocked=result.blocked)

    # --- structured tasks --------------------------------------------------------------

    async def score_turn(self, data: TurnScoreInput) -> TurnScoreResult:
        prompt = render_turn_score_input(
            phase=data.phase,
            mode=data.mode,
            question_text=data.question_text,
            answer_text=data.answer_text,
            reference_notes=data.reference_notes,
        )
        return await self._llm.score_turn(prompt)

    async def explain_thought(self, data: ThoughtExplainInput) -> ThoughtExplanation:
        prompt = render_thought_input(
            agent=data.agent,
            agent_text=data.agent_text,
            phase=data.phase,
            recent_transcript=data.recent_transcript,
        )
        return await self._llm.explain_thought(prompt)

    async def write_report(self, data: ReportWriterInput) -> ReportNarrativeResult:
        prompt = render_report_input(
            mode=data.mode,
            company_name=data.company_name,
            metrics_summary=data.metrics_summary,
            transcript_summary=data.transcript_summary,
        )
        return await self._llm.write_report(prompt)

    async def parse_resume(self, resume_text: str) -> CandidateProfileResult:
        return await self._llm.parse_resume(render_resume_input(resume_text))

    async def assess_contribution(
        self, raw_text: str, company_hint: str | None, round_hint: str | None
    ) -> ContributionAssessmentResult:
        prompt = render_contribution_input(
            raw_text=raw_text, company_hint=company_hint, round_hint=round_hint
        )
        return await self._llm.assess_contribution(prompt)

    async def scrub_pii(self, text: str) -> ScrubbedText:
        redacted, pre_removed = redact_contact_details(text)
        result = await self._llm.scrub_pii(render_scrub_input(redacted))
        removed = sorted(pre_removed | set(result.removed_entity_types))
        return ScrubbedText(text=result.text, removed_entity_types=removed)
