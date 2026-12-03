"""Audio-path facade: routing, stress rules, code results, phases, scoring and budgets."""

from uuid import uuid4

from mockos.modules.code_exec.application.public import ProblemCriteria
from mockos.modules.interview.application.public import (
    AgentTurnPlan,
    Route,
    TranscriptAppend,
    TurnSignals,
    WordTiming,
)
from mockos.shared.events import PhaseChanged
from mockos.shared.types import AgentId, EndReason, Phase, SessionId, Speaker

from .conftest import Harness

MIN = 60_000


def _cand(
    text: str, start: int, end: int, words: list[WordTiming] | None = None
) -> TranscriptAppend:
    return TranscriptAppend(
        speaker=Speaker.CANDIDATE, text=text, start_ms=start, end_ms=end, words=words or []
    )


def _agent(
    speaker: Speaker, text: str, start: int, end: int, interrupted: bool = False
) -> TranscriptAppend:
    return TranscriptAppend(
        speaker=speaker, text=text, start_ms=start, end_ms=end, interrupted=interrupted
    )


def _decide(
    h: Harness,
    sid: SessionId,
    now: int = 0,
    *,
    handoff_to: AgentId | None = None,
    silence_ms: int = 0,
) -> Route:
    return h.service.decide_next_speaker(
        sid, TurnSignals(now_ms=now, handoff_to=handoff_to, silence_ms=silence_ms)
    )


def _commit(h: Harness, sid: SessionId, route: Route, now: int = 0) -> AgentTurnPlan:
    return h.service.commit_route(sid, route, now)


def _phase(h: Harness, sid: SessionId) -> Phase:
    runtime = h.registry.get(sid)
    assert runtime is not None
    return runtime.state.phase


async def _live(h: Harness) -> tuple[SessionId, object]:
    owner, sid = await h.new_candidate_session()
    await h.service.attach_pipeline(sid, owner)
    await h.settle()
    return sid, owner


async def _advance_to(h: Harness, sid: SessionId, target: Phase) -> None:
    """Drive the phase machine at turn boundaries until ``target`` is current."""
    for _ in range(10):
        if _phase(h, sid) == target:
            return
        h.service.signal_topic_exhausted(sid)
        route = _decide(h, sid, now=0)
        _commit(h, sid, route, now=0)
    raise AssertionError(f"could not reach {target}")


async def _candidate_turn(h: Harness, sid: SessionId, comfort: float, start: int, end: int) -> None:
    h.evaluation.next_comfort = comfort
    h.service.append_transcript(sid, _cand("answer", start, end))
    await h.settle()


async def _into_dsa_with_history(h: Harness, sid: SessionId) -> None:
    await _advance_to(h, sid, Phase.DSA)
    h.service.append_transcript(sid, _agent(Speaker.TECHNICAL, "explain", 0, 1000))
    await h.settle()


async def test_route_is_recorded_as_thought_on_commit(harness: Harness) -> None:
    """FR-EVAL-2: every committed route writes a deterministic route thought event."""
    sid, _ = await _live(harness)
    route = _decide(harness, sid, now=0)
    _commit(harness, sid, route, now=0)
    await harness.service.flush_writes()
    kinds = [t.kind for t in harness.evaluation.thoughts]
    assert "route" in kinds
    assert harness.evaluation.thoughts[0].agent.value == route.agent.value


async def test_stress_fires_after_two_consecutive_high_comfort_turns(harness: Harness) -> None:
    """FR-VOICE-3: stress is routed only after two consecutive completed turns above 0.85."""
    sid, _ = await _live(harness)
    await _into_dsa_with_history(harness, sid)
    await _candidate_turn(harness, sid, 0.9, 1000, 4000)
    assert _decide(harness, sid, now=4000).agent != AgentId.STRESS
    await _candidate_turn(harness, sid, 0.9, 4000, 7000)
    route = _decide(harness, sid, now=7000)
    assert route.agent == AgentId.STRESS
    assert route.reason == "stress_rule"
    plan = _commit(harness, sid, route, now=7000)
    assert plan.agent == AgentId.STRESS
    assert plan.voice_id == "voice-stress"
    runtime = harness.registry.get(sid)
    assert runtime is not None
    assert runtime.state.stress_applied is True
    await harness.service.flush_writes()
    assert any(
        t.kind == "interrupt" and t.trigger == "stress_rule" for t in harness.evaluation.thoughts
    )


async def test_stress_not_reissued_until_a_non_stress_agent_completes(harness: Harness) -> None:
    """FR-VOICE-3: stress_applied resets only after a non-stress agent completes a turn."""
    sid, _ = await _live(harness)
    await _into_dsa_with_history(harness, sid)
    await _candidate_turn(harness, sid, 0.9, 1000, 4000)
    await _candidate_turn(harness, sid, 0.9, 4000, 7000)
    _commit(harness, sid, _decide(harness, sid, now=7000), now=7000)
    harness.service.append_transcript(sid, _agent(Speaker.STRESS, "really?", 7000, 8000))
    await harness.settle()
    assert _decide(harness, sid, now=8000).agent != AgentId.STRESS
    harness.service.append_transcript(sid, _agent(Speaker.TECHNICAL, "ok", 8000, 9000))
    await harness.settle()
    assert _decide(harness, sid, now=9000).agent == AgentId.STRESS


async def test_interrupted_agent_turn_does_not_reset_stress(harness: Harness) -> None:
    """A barged-in agent turn did not complete, so stress stays applied."""
    sid, _ = await _live(harness)
    await _into_dsa_with_history(harness, sid)
    await _candidate_turn(harness, sid, 0.9, 1000, 4000)
    await _candidate_turn(harness, sid, 0.9, 4000, 7000)
    _commit(harness, sid, _decide(harness, sid, now=7000), now=7000)
    harness.service.append_transcript(
        sid, _agent(Speaker.TECHNICAL, "wait", 7000, 7500, interrupted=True)
    )
    await harness.settle()
    runtime = harness.registry.get(sid)
    assert runtime is not None
    assert runtime.state.stress_applied is True


async def test_deferred_stress_runs_only_while_comfort_holds(harness: Harness) -> None:
    """FR-VOICE-4: a deferred stress interrupt runs at end of turn only if still warranted."""
    sid, _ = await _live(harness)
    await _into_dsa_with_history(harness, sid)
    await _candidate_turn(harness, sid, 0.9, 1000, 4000)
    harness.service.record_stress_deferred(sid, 4000)
    assert _decide(harness, sid, now=4000).reason == "deferred_stress"

    await _candidate_turn(harness, sid, 0.1, 4000, 5000)
    await _candidate_turn(harness, sid, 0.1, 5000, 6000)
    assert _decide(harness, sid, now=6000).reason != "deferred_stress"


async def test_deferred_stress_interrupt_is_recorded_as_thought(harness: Harness) -> None:
    """FR-EVAL-2 / FR-GHOST-3: a stress interrupt deferred by barge-in writes an
    ``interrupt_deferred`` thought (Ghost Mode covers 100 % of stress interrupts)."""
    sid, _ = await _live(harness)
    await _into_dsa_with_history(harness, sid)
    await _candidate_turn(harness, sid, 0.9, 1000, 4000)
    harness.service.record_stress_deferred(sid, 4000)
    await harness.service.flush_writes()
    deferred = [t for t in harness.evaluation.thoughts if t.kind == "interrupt_deferred"]
    assert len(deferred) == 1
    assert deferred[0].agent.value == "stress"
    assert deferred[0].t_ms == 4000


async def test_claimed_complexity_reaches_session_access(harness: Harness) -> None:
    """FR-CODE-4: the evaluator's complexity claim is exposed via SessionAccess so code_exec
    can fill STUDENT_CLAIMED_COMPLEXITY in the <code_result> block."""
    sid, _ = await _live(harness)
    await _into_dsa_with_history(harness, sid)
    harness.evaluation.next_claimed_complexity = "O(n log n)"
    await _candidate_turn(harness, sid, 0.5, 1000, 4000)
    access = await harness.service.get_session_access(sid)
    assert access is not None
    assert access.claimed_complexity == "O(n log n)"
    harness.evaluation.next_claimed_complexity = None  # a later turn without a claim keeps it
    await _candidate_turn(harness, sid, 0.5, 4000, 6000)
    access = await harness.service.get_session_access(sid)
    assert access is not None
    assert access.claimed_complexity == "O(n log n)"


async def test_barge_in_blocks_mid_answer_interrupt_until_candidate_ends(harness: Harness) -> None:
    """FR-VOICE-4: candidate barge-in always wins over an agent interrupt."""
    sid, _ = await _live(harness)
    await _into_dsa_with_history(harness, sid)
    await _candidate_turn(harness, sid, 0.9, 1000, 4000)
    await _candidate_turn(harness, sid, 0.9, 4000, 7000)
    harness.service.record_barge_in(sid, 8000)
    assert harness.service.can_stress_interrupt(sid, 80_000, 8000) is False
    harness.service.append_transcript(sid, _cand("end", 8000, 9000))
    await harness.settle()
    assert harness.service.can_stress_interrupt(sid, 80_000, 9000) is True


async def test_mid_answer_interrupt_needs_long_answer_and_consecutive_comfort(
    harness: Harness,
) -> None:
    """FR-VOICE-3: long answer AND comfort above threshold for 2 turns (not just one)."""
    sid, _ = await _live(harness)
    await _into_dsa_with_history(harness, sid)
    await _candidate_turn(harness, sid, 0.9, 1000, 4000)
    assert harness.service.can_stress_interrupt(sid, 80_000, 4000) is False
    await _candidate_turn(harness, sid, 0.9, 4000, 7000)
    assert harness.service.can_stress_interrupt(sid, 20_000, 7000) is False
    assert harness.service.can_stress_interrupt(sid, 80_000, 7000) is True


async def test_silence_nudge_routes_to_hr_and_never_stress(harness: Harness) -> None:
    """FR-VOICE-6: silence >= SILENCE_NUDGE_MS -> HR breather even when stress is warranted."""
    sid, _ = await _live(harness)
    await _into_dsa_with_history(harness, sid)
    await _candidate_turn(harness, sid, 0.9, 1000, 4000)
    await _candidate_turn(harness, sid, 0.9, 4000, 7000)
    route = _decide(harness, sid, now=20_000, silence_ms=8_000)
    assert route.agent == AgentId.HR
    assert route.reason == "silence_nudge"


async def test_pending_code_result_routes_to_tech_and_is_consumed_once(harness: Harness) -> None:
    """FR-CODE-4: a code result prioritises the Technical Lead, and its block is spoken once."""
    sid, _ = await _live(harness)
    await _advance_to(harness, sid, Phase.HR)
    submission = uuid4()
    await harness.service.inject_code_result(
        sid, submission, "<code_result>2/3 passed</code_result>"
    )
    route = _decide(harness, sid, now=0)
    assert route.agent == AgentId.TECHNICAL
    assert route.reason == "pending_code_result"
    plan = _commit(harness, sid, route, now=0)
    block = harness.agents.prompts[-1].code_result_block
    assert block is not None
    assert "<code_result>2/3 passed</code_result>" in block
    assert plan.agent == AgentId.TECHNICAL
    runtime = harness.registry.get(sid)
    assert runtime is not None
    assert runtime.state.pending_code_result is None


async def test_entering_coding_assigns_problem_and_publishes_phase(harness: Harness) -> None:
    """FR-CODE-1: entering CODING asks code_exec for a problem and publishes PhaseChanged."""
    sid, _ = await _live(harness)
    await _advance_to(harness, sid, Phase.CODING)
    await harness.settle()
    assert harness.code_exec.assigned
    assert harness.code_exec.assigned[0][0] == sid
    assert isinstance(harness.code_exec.assigned[0][1], ProblemCriteria)
    phases = [e.phase for e in harness.events if isinstance(e, PhaseChanged)]
    assert Phase.CODING in phases


async def test_phase_change_writes_thought_and_publishes_event(harness: Harness) -> None:
    """FR-MODE-1: phase transitions are published and recorded as phase_change thoughts."""
    sid, _ = await _live(harness)
    await _advance_to(harness, sid, Phase.DSA)
    await harness.settle()
    await harness.service.flush_writes()
    assert any(t.kind == "phase_change" for t in harness.evaluation.thoughts)
    assert any(isinstance(e, PhaseChanged) and e.phase == Phase.DSA for e in harness.events)


async def test_questions_are_loaded_in_background_and_marked_asked(harness: Harness) -> None:
    """Retrieval runs off the audio path; cached questions reach the prompt and are marked asked."""
    from mockos.modules.corpus.application.public import QuestionCandidate
    from mockos.shared.types import Difficulty

    qid = uuid4()
    harness.corpus.questions = [
        QuestionCandidate(
            id=qid,
            prompt="Reverse a list.",
            topic="arrays",
            round_type="dsa",
            difficulty=Difficulty.EASY,
            reference_notes="two pointers",
            verified=True,
        )
    ]
    sid, _ = await _live(harness)
    await _advance_to(harness, sid, Phase.DSA)
    await harness.settle()
    runtime = harness.registry.get(sid)
    assert runtime is not None
    assert [q.prompt for q in runtime.state.upcoming_questions] == ["Reverse a list."]
    assert harness.corpus.asked
    assert qid in harness.corpus.asked[-1]
    route = _decide(harness, sid, now=0)
    _commit(harness, sid, route, now=0)
    assert "Reverse a list." in harness.agents.prompts[-1].rag_snippets


async def test_candidate_turn_is_scored_once_and_applied_in_order(harness: Harness) -> None:
    """FR-EVAL-1: each candidate turn is scored in the background; double application is a no-op."""
    sid, _ = await _live(harness)
    words = [WordTiming(word="hi", start_ms=0, end_ms=300, confidence=0.9)]
    harness.service.append_transcript(sid, _cand("hi there", 0, 1000, words))
    await harness.settle()
    await harness.service.apply_turn_score(sid, 0, 0.8, 0.5)
    runtime = harness.registry.get(sid)
    assert runtime is not None
    assert runtime.state.comfort_history == [0.5]
    assert harness.evaluation.scores
    assert harness.evaluation.scores[0].words[0].word == "hi"


async def test_budget_exhaustion_moves_session_to_closing(harness: Harness) -> None:
    """NFR-COST-1: crossing the LLM token budget forces CLOSING at the next turn boundary."""
    sid, _ = await _live(harness)
    harness.service.add_usage(sid, llm_tokens=200_001, tts_chars=0)
    route = _decide(harness, sid, now=0)
    assert route.phase == Phase.CLOSING
    _commit(harness, sid, route, now=0)
    assert _phase(harness, sid) == Phase.CLOSING


async def test_checkpoint_and_transcript_are_written_behind(harness: Harness) -> None:
    """NFR-REL-1: each completed turn queues a transcript row and a checkpoint at its version."""
    sid, _ = await _live(harness)
    seq = harness.service.append_transcript(sid, _agent(Speaker.HR, "hello", 0, 900))
    assert seq == 0
    await harness.service._queue.flush_once()
    rows = await harness.transcripts.list_for_session(sid)
    assert [r.text for r in rows] == ["hello"]
    checkpoint = harness.checkpoints.rows[sid]
    assert checkpoint.version == 1


async def test_handoff_is_honoured_through_the_facade(harness: Harness) -> None:
    sid, _ = await _live(harness)
    await _into_dsa_with_history(harness, sid)
    route = _decide(harness, sid, now=1000, handoff_to=AgentId.HR)
    assert route.agent == AgentId.HR
    assert route.reason == "handoff"


async def test_end_session_clears_timers_so_no_second_limit_end(harness: Harness) -> None:
    """Ending from the time-limit path must not cancel the task that is running it."""
    sid, _owner = await _live(harness)
    await harness.service.end_session(sid, EndReason.TIME_LIMIT)
    await harness.settle()
    assert harness.registry.get(sid) is None
