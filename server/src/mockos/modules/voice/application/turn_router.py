"""``TurnRouter`` adapter over the interview facade (application layer may import
``interview.application.public``; providers may not)."""

from __future__ import annotations

from typing import cast

from mockos.modules.interview.application.public import (
    InterviewFacade,
    Route,
    RouteReason,
    TranscriptAppend,
    TurnLatency,
    TurnSignals,
    WordTiming,
)
from mockos.modules.voice.application.ports import (
    RouteDecision,
    TranscriptSegment,
    TurnPlan,
    TurnRecord,
)
from mockos.shared.types import AgentId, SessionId


class InterviewTurnRouter:
    def __init__(self, interview: InterviewFacade) -> None:
        self._interview = interview

    def decide_route(
        self, session_id: SessionId, *, now_ms: int, eager: bool, silence_ms: int
    ) -> RouteDecision:
        route = self._interview.decide_next_speaker(
            session_id, TurnSignals(now_ms=now_ms, eager=eager, silence_ms=silence_ms)
        )
        return RouteDecision(
            agent=route.agent,
            reason=route.reason,
            pose=route.pose,
            phase=route.phase,
            is_stress_interrupt=route.is_stress_interrupt,
        )

    def commit_route(self, session_id: SessionId, decision: RouteDecision, now_ms: int) -> TurnPlan:
        plan = self._interview.commit_route(
            session_id,
            Route(
                agent=decision.agent,
                reason=cast("RouteReason", decision.reason),  # produced by decide_route only
                pose=decision.pose,
                phase=decision.phase,
                is_stress_interrupt=decision.is_stress_interrupt,
            ),
            now_ms,
        )
        return TurnPlan(
            agent=plan.agent,
            system_prompt=plan.system_prompt,
            voice_id=plan.voice_id,
            pose=plan.pose,
        )

    def can_stress_interrupt(
        self, session_id: SessionId, candidate_speaking_ms: int, now_ms: int
    ) -> bool:
        return self._interview.can_stress_interrupt(session_id, candidate_speaking_ms, now_ms)

    def stress_still_warranted(self, session_id: SessionId) -> bool:
        return self._interview.stress_still_warranted(session_id)

    def record_barge_in(self, session_id: SessionId, now_ms: int) -> None:
        self._interview.record_barge_in(session_id, now_ms)

    def record_stress_deferred(self, session_id: SessionId, now_ms: int) -> None:
        self._interview.record_stress_deferred(session_id, now_ms)

    def append_transcript(self, session_id: SessionId, segment: TranscriptSegment) -> int:
        return self._interview.append_transcript(
            session_id,
            TranscriptAppend(
                speaker=segment.speaker,
                text=segment.text,
                start_ms=segment.start_ms,
                end_ms=segment.end_ms,
                interrupted=segment.interrupted,
                words=[
                    WordTiming(
                        word=w.word, start_ms=w.start_ms, end_ms=w.end_ms, confidence=w.confidence
                    )
                    for w in segment.words
                ],
            ),
        )

    def last_agent_utterance(self, session_id: SessionId) -> tuple[AgentId, str] | None:
        return self._interview.last_agent_utterance(session_id)

    def record_turn_latency(self, session_id: SessionId, record: TurnRecord) -> None:
        self._interview.record_turn_latency(
            session_id,
            TurnLatency(
                eot_ms=record.eot_ms,
                first_audio_ms=record.first_audio_ms,
                eager_eot_ms=record.eager_eot_ms,
                speculation_hit=record.speculation_hit,
            ),
        )

    def add_usage(self, session_id: SessionId, llm_tokens: int, tts_chars: int) -> None:
        self._interview.add_usage(session_id, llm_tokens, tts_chars)
