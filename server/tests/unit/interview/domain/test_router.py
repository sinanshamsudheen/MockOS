"""Router priority order (AI_AGENTS.md §4, TESTING.md §1) and silence rules (VOICE_PIPELINE §9)."""

from mockos.modules.interview.domain.models import InterviewState
from mockos.modules.interview.domain.phases import apply_transition
from mockos.modules.interview.domain.router import RouterSignals, decide_next_speaker
from mockos.modules.interview.domain.rules import RulesConfig
from mockos.shared.types import AgentId, FocusTopic, InterviewMode, Phase

MIN = 60_000


def phase_index_of(state, phase):  # type: ignore[no-untyped-def]
    index = state.plan.slot_index(phase)
    assert index is not None, f"{phase} not in plan"
    return index


HIGH = 0.9  # comfort score above STRESS_COMFORT_THRESHOLD (0.85)
LOW = 0.2


def _route(state: InterviewState, rules: RulesConfig, *, now_ms: int = 0, **signals):  # type: ignore[no-untyped-def]
    return decide_next_speaker(state.snapshot(), RouterSignals(now_ms=now_ms, **signals), rules)


def _dsa_state(make_state, *comfort: float):  # type: ignore[no-untyped-def]
    state = make_state(InterviewMode.FULL_PANEL, comfort=comfort)
    apply_transition(state, phase_index_of(state, Phase.DSA), now_ms=0)
    state.phase_turns = 1
    return state


# --- FR-VOICE-3: stress rule ---------------------------------------------------------


def test_stress_fires_at_exactly_two_consecutive_turns_above_threshold(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    """FR-VOICE-3: stress fires after 2 consecutive completed turns > 0.85."""
    state = _dsa_state(make_state, HIGH, HIGH)
    decision = _route(state, rules, now_ms=MIN)
    assert decision.agent == AgentId.STRESS
    assert decision.reason == "stress_rule"
    assert decision.is_stress_interrupt is True


def test_stress_does_not_fire_on_a_single_turn(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    """FR-VOICE-3: one turn above threshold is not enough."""
    state = _dsa_state(make_state, LOW, HIGH)
    assert _route(state, rules).agent == AgentId.TECHNICAL


def test_stress_uses_ema_not_raw_turn_scores(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    """Raw [0.95, 0.95] would fire, but the EMA series is [0.2, 0.575, 0.7625]: no stress."""
    state = _dsa_state(make_state, 0.2, 0.95, 0.95)
    assert _route(state, rules).agent == AgentId.TECHNICAL


def test_stress_fires_when_ema_stays_above_threshold(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    """EMA series of [0.95, 0.95, 0.9] is [0.95, 0.95, 0.925]: fires."""
    state = _dsa_state(make_state, 0.95, 0.95, 0.9)
    assert _route(state, rules).agent == AgentId.STRESS


def test_exactly_threshold_does_not_fire(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    """FR-VOICE-3: strictly greater than 0.85."""
    state = _dsa_state(make_state, 0.85, 0.85)
    assert _route(state, rules).agent == AgentId.TECHNICAL


def test_stress_does_not_fire_when_already_applied(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    """stress_applied blocks a second stress route until a non-stress agent completes a turn."""
    state = _dsa_state(make_state, HIGH, HIGH)
    state.stress_applied = True
    assert _route(state, rules).agent == AgentId.TECHNICAL


def test_stress_does_not_fire_in_focus_hr(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    """Focus(HR): stress is never allowed."""
    state = make_state(InterviewMode.FOCUS, focus=FocusTopic.HR, comfort=(HIGH, HIGH))
    decision = _route(state, rules)
    assert decision.agent == AgentId.HR
    assert decision.reason == "phase_owner"


def test_stress_does_not_fire_in_coding_with_editor_focused(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = make_state(InterviewMode.FULL_PANEL, comfort=(HIGH, HIGH))
    apply_transition(state, phase_index_of(state, Phase.CODING), now_ms=0)
    state.phase_turns = 1
    state.editor_focused = True
    assert _route(state, rules).agent == AgentId.TECHNICAL
    state.editor_focused = False
    assert _route(state, rules).agent == AgentId.STRESS


def test_blitz_stress_is_active_from_session_start(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = make_state(InterviewMode.BLITZ, comfort=(HIGH, HIGH))
    assert _route(state, rules, now_ms=0).agent == AgentId.STRESS


# --- FR-VOICE-6: silence -----------------------------------------------------------


def test_silence_nudge_routes_to_hr_in_tech_phase(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    """FR-VOICE-6: >= SILENCE_NUDGE_MS in a tech phase -> HR breather."""
    state = _dsa_state(make_state)
    decision = _route(state, rules, silence_ms=rules.silence_nudge_ms)
    assert decision.agent == AgentId.HR
    assert decision.reason == "silence_nudge"


def test_silence_nudge_outranks_stress_rule(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    """FR-VOICE-6: silence never routes to Stress, even when the stress rule is satisfied."""
    state = _dsa_state(make_state, HIGH, HIGH)
    state.stress_deferred = True
    decision = _route(state, rules, silence_ms=rules.silence_nudge_ms)
    assert decision.agent == AgentId.HR
    assert decision.reason == "silence_nudge"


def test_silence_nudge_below_threshold_is_ignored(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = _dsa_state(make_state)
    assert _route(state, rules, silence_ms=rules.silence_nudge_ms - 1).agent == AgentId.TECHNICAL


def test_silence_nudge_without_hr_falls_back_to_phase_owner(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    """Blitz and Focus(DSA) have no HR: the nudge goes to the owner, never to Stress."""
    for state in (
        make_state(InterviewMode.BLITZ, comfort=(HIGH, HIGH)),
        make_state(InterviewMode.FOCUS, focus=FocusTopic.DSA),
    ):
        decision = _route(state, rules, silence_ms=rules.silence_nudge_ms)
        assert decision.agent == AgentId.TECHNICAL
        assert decision.reason == "silence_nudge"


def test_silence_skip_routes_current_agent(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = _dsa_state(make_state)
    state.active_agent = AgentId.HR
    decision = _route(state, rules, silence_ms=rules.silence_skip_ms)
    assert decision.agent == AgentId.HR
    assert decision.reason == "silence_skip"


def test_silence_skip_never_routes_to_stress(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = make_state(InterviewMode.BLITZ, comfort=(HIGH, HIGH))
    state.active_agent = AgentId.STRESS
    decision = _route(state, rules, silence_ms=rules.silence_skip_ms)
    assert decision.agent == AgentId.TECHNICAL
    assert decision.reason == "silence_skip"


# --- deferred stress -----------------------------------------------------------------


def test_deferred_stress_executes_while_comfort_holds(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = _dsa_state(make_state, HIGH)
    state.stress_deferred = True
    decision = _route(state, rules)
    assert decision.agent == AgentId.STRESS
    assert decision.reason == "deferred_stress"


def test_deferred_stress_dropped_if_comfort_fell(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    """Deferred stress is dropped when comfort_level has fallen below the threshold."""
    state = _dsa_state(make_state, HIGH, LOW, LOW, LOW)
    state.stress_deferred = True
    decision = _route(state, rules)
    assert decision.agent == AgentId.TECHNICAL
    assert decision.reason != "deferred_stress"


def test_deferred_stress_outranks_stress_rule_reason(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = _dsa_state(make_state, HIGH, HIGH)
    state.stress_deferred = True
    assert _route(state, rules).reason == "deferred_stress"


# --- FR-CODE-4 / handoff / phase owner ----------------------------------------------


def test_pending_code_result_routes_to_technical(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    """FR-CODE-4: pending code result prioritises the Technical Lead over handoff and owner."""
    from uuid import uuid4

    from mockos.modules.interview.domain.models import CodeResultSummary

    state = make_state(InterviewMode.FULL_PANEL)
    apply_transition(state, phase_index_of(state, Phase.HR), now_ms=0)
    state.phase_turns = 2
    state.pending_code_result = CodeResultSummary(submission_id=uuid4(), summary_block="x")
    decision = _route(state, rules, handoff_to=AgentId.HR)
    assert decision.agent == AgentId.TECHNICAL
    assert decision.reason == "pending_code_result"


def test_valid_handoff_is_honoured(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = _dsa_state(make_state)
    decision = _route(state, rules, handoff_to=AgentId.HR)
    assert decision.agent == AgentId.HR
    assert decision.reason == "handoff"


def test_handoff_to_stress_is_ignored(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = _dsa_state(make_state)
    decision = _route(state, rules, handoff_to=AgentId.STRESS)
    assert decision.agent == AgentId.TECHNICAL


def test_handoff_to_agent_not_on_panel_is_ignored(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = make_state(InterviewMode.BLITZ)
    decision = _route(state, rules, handoff_to=AgentId.HR)
    assert decision.agent == AgentId.TECHNICAL


def test_opening_turn_of_phase_is_phase_owner(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = make_state(InterviewMode.FULL_PANEL)
    decision = _route(state, rules)
    assert decision.agent == AgentId.HR
    assert decision.reason == "phase_owner"
    assert decision.phase == Phase.INTRO


def test_later_turn_in_phase_is_default_owner(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = _dsa_state(make_state)
    decision = _route(state, rules)
    assert decision.reason == "default"


def test_expired_phase_timer_routes_next_phase_owner(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    """INTRO is 2 minutes: at 2 minutes the Technical Lead opens DSA."""
    state = make_state(InterviewMode.FULL_PANEL)
    decision = _route(state, rules, now_ms=2 * MIN)
    assert decision.phase == Phase.DSA
    assert decision.agent == AgentId.TECHNICAL


def test_topic_exhausted_moves_to_next_phase(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = _dsa_state(make_state)
    state.topic_exhausted = True
    decision = _route(state, rules, now_ms=MIN)
    assert decision.phase == Phase.CODING


def test_force_closing_routes_to_closing_owner(make_state, rules) -> None:  # type: ignore[no-untyped-def]
    state = _dsa_state(make_state)
    state.force_closing = True
    decision = _route(state, rules, now_ms=MIN)
    assert decision.phase == Phase.CLOSING
    assert decision.agent == AgentId.HR


def test_rules_config_is_used_not_defaults(make_state) -> None:  # type: ignore[no-untyped-def]
    """Thresholds come from the config object, not module constants."""
    strict = RulesConfig(
        stress_comfort_threshold=0.99,
        stress_consecutive_turns=2,
        stress_long_answer_ms=75_000,
        silence_nudge_ms=8_000,
        silence_skip_ms=30_000,
    )
    state = _dsa_state(make_state, HIGH, HIGH)
    assert _route(state, strict).agent == AgentId.TECHNICAL
