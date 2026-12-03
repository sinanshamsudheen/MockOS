"""report.py: Moment of Loss, radar assembly, annotated transcript, metrics, Ghost coverage."""

from __future__ import annotations

import pytest

from mockos.modules.evaluation.domain.models import EvaluationTuning, WordTiming
from mockos.modules.evaluation.domain.report import (
    RADAR_AXES,
    RadarAxisName,
    RadarJudgement,
    TranscriptTurn,
    annotate,
    assemble_radar,
    coverage_ratio,
    deterministic_radar,
    find_moment_of_loss,
    quality_drop_seqs,
    summarize_metrics,
)
from mockos.modules.evaluation.domain.scoring import ScoringConfig
from mockos.shared.types import AgentId, AnswerColor, Phase, Speaker

TUNING = EvaluationTuning()
CFG = ScoringConfig()


def _cand(seq: int, quality: float, text: str = "answer", t: int = 0) -> TranscriptTurn:
    return TranscriptTurn(
        seq=seq,
        speaker=Speaker.CANDIDATE,
        phase=Phase.DSA,
        text=text,
        start_ms=t,
        end_ms=t + 1000,
        quality=quality,
        technical=quality,
        clarity=quality,
        completeness=quality,
        acoustic=0.9,
    )


def _agent(seq: int, speaker: Speaker, text: str, t: int = 0) -> TranscriptTurn:
    return TranscriptTurn(
        seq=seq,
        speaker=speaker,
        phase=Phase.DSA,
        text=text,
        start_ms=t,
        end_ms=t + 1000,
    )


# --- Moment of Loss -------------------------------------------------------------------


def test_moment_of_loss_picks_largest_single_turn_drop() -> None:
    """FR-XRAY-4: the largest drop between consecutive candidate turns wins."""
    turns = [
        _cand(1, 0.9, t=0),
        _agent(2, Speaker.TECHNICAL, "Next question.", t=1000),
        _cand(3, 0.5, "Sorry, I am not sure.", t=2000),  # drop 0.4 (largest)
        _agent(4, Speaker.HR, "Let us move on.", t=3000),
        _cand(5, 0.45, "ok.", t=4000),  # drop 0.05
        _cand(6, 0.95, "Now I see it.", t=5000),  # rise
    ]
    loss = find_moment_of_loss(turns, TUNING.hedging_phrases, TUNING.next_action_max_chars)
    assert loss is not None
    assert loss.seq == 3
    assert loss.t_ms == 3000  # end of the dropped turn
    assert loss.quality_before == pytest.approx(0.9)
    assert loss.quality_after == pytest.approx(0.5)
    assert loss.drop == pytest.approx(0.4)
    assert loss.sentence == "Sorry, I am not sure."
    assert loss.next_agent is AgentId.HR
    assert loss.next_agent_action == "Let us move on."


def test_moment_of_loss_none_without_any_drop() -> None:
    turns = [_cand(1, 0.4), _cand(2, 0.6), _cand(3, 0.6)]
    assert find_moment_of_loss(turns, TUNING.hedging_phrases, 100) is None


def test_moment_of_loss_none_without_scored_candidate_turns() -> None:
    assert find_moment_of_loss([_agent(1, Speaker.HR, "hi")], (), 100) is None


def test_moment_of_loss_without_following_agent_has_no_next_action() -> None:
    turns = [_cand(1, 0.9), _cand(2, 0.2, "I guess it works.")]
    loss = find_moment_of_loss(turns, TUNING.hedging_phrases, 100)
    assert loss is not None
    assert loss.next_agent is None
    assert loss.next_agent_action is None


def test_moment_of_loss_sentence_prefers_most_hedged_sentence() -> None:
    text = "The complexity is linear. I think maybe it is quadratic. Yes."
    turns = [_cand(1, 0.9), _cand(2, 0.3, text), _agent(3, Speaker.TECHNICAL, "Why?")]
    loss = find_moment_of_loss(turns, TUNING.hedging_phrases, 100)
    assert loss is not None
    assert loss.sentence == "I think maybe it is quadratic."


def test_moment_of_loss_sentence_tie_takes_first() -> None:
    text = "First sentence here. Second sentence here."
    turns = [_cand(1, 0.9), _cand(2, 0.3, text)]
    loss = find_moment_of_loss(turns, TUNING.hedging_phrases, 100)
    assert loss is not None
    assert loss.sentence == "First sentence here."


def test_next_action_is_truncated_to_limit() -> None:
    turns = [_cand(1, 0.9), _cand(2, 0.1), _agent(3, Speaker.STRESS, "x" * 500)]
    loss = find_moment_of_loss(turns, TUNING.hedging_phrases, 40)
    assert loss is not None
    assert loss.next_agent_action is not None
    assert len(loss.next_agent_action) == 40


# --- quality drops (Ghost coverage) ------------------------------------------------------


def test_quality_drop_seqs_uses_threshold_inclusively() -> None:
    """FR-GHOST-3: every drop at or beyond the threshold is listed."""
    turns = [_cand(1, 0.9), _cand(2, 0.65), _cand(3, 0.7), _cand(4, 0.2)]
    assert quality_drop_seqs(turns, CFG) == [2, 4]


def test_coverage_ratio_bounds_and_empty() -> None:
    """FR-GHOST-3: coverage = annotated / expected; vacuously 1.0 when nothing expected."""
    assert coverage_ratio(0, 0) == 1.0
    assert coverage_ratio(10, 9) == pytest.approx(0.9)
    assert coverage_ratio(4, 4) == 1.0
    assert coverage_ratio(2, 5) == 1.0  # never above 1


# --- radar ---------------------------------------------------------------------------


def _judgement(axis: RadarAxisName, score: float) -> RadarJudgement:
    return RadarJudgement(axis=axis, score=score, justification=f"{axis} because")


def _fallback() -> dict[RadarAxisName, RadarJudgement]:
    return {axis: _judgement(axis, 0.1) for axis in RADAR_AXES}


def test_radar_has_six_axes_in_fixed_order() -> None:
    """FR-XRAY-3: six-axis competency radar."""
    radar = assemble_radar([], _fallback(), {}, 0.5, "Generic baseline")
    assert [a.axis for a in radar.axes] == list(RADAR_AXES)
    assert len(RADAR_AXES) == 6


def test_radar_uses_llm_scores_and_baseline() -> None:
    judgements = [_judgement(a, 0.8) for a in RADAR_AXES]
    baseline = {"technical_depth": 0.7}
    radar = assemble_radar(judgements, _fallback(), baseline, 0.5, "Amazon profile")
    tech = radar.axes[0]
    assert tech.score == pytest.approx(0.8)
    assert tech.baseline == pytest.approx(0.7)
    assert radar.axes[1].baseline == pytest.approx(0.5)  # missing axis -> default
    assert radar.baseline_label == "Amazon profile"


def test_radar_duplicate_judgement_takes_first() -> None:
    judgements = [_judgement("cultural_fit", 0.9), _judgement("cultural_fit", 0.1)]
    radar = assemble_radar(judgements, _fallback(), {}, 0.5, "x")
    cultural = next(a for a in radar.axes if a.axis == "cultural_fit")
    assert cultural.score == pytest.approx(0.9)


def test_radar_missing_axis_is_filled_from_fallback() -> None:
    judgements = [_judgement(a, 0.8) for a in RADAR_AXES if a != "pressure_handling"]
    radar = assemble_radar(judgements, _fallback(), {}, 0.5, "x")
    pressure = next(a for a in radar.axes if a.axis == "pressure_handling")
    assert pressure.score == pytest.approx(0.1)


def test_deterministic_radar_covers_all_axes_and_is_bounded() -> None:
    turns = [_cand(1, 0.8), _agent(2, Speaker.HR, "Tell me more."), _cand(3, 0.4)]
    judged = deterministic_radar(turns)
    assert set(judged) == set(RADAR_AXES)
    assert all(0.0 <= j.score <= 1.0 for j in judged.values())
    assert all(j.justification for j in judged.values())


def test_deterministic_pressure_uses_answers_after_stress_turn() -> None:
    turns = [
        _agent(1, Speaker.STRESS, "Really?"),
        _cand(2, 0.2),
        _cand(3, 0.9),
    ]
    judged = deterministic_radar(turns)
    assert judged["pressure_handling"].score == pytest.approx(0.2)


def test_deterministic_radar_without_candidate_turns_is_zero() -> None:
    judged = deterministic_radar([])
    assert all(j.score == 0.0 for j in judged.values())


# --- annotation and metrics -------------------------------------------------------------


def test_annotate_colors_candidate_turns_and_marks_fillers() -> None:
    """FR-XRAY-1 / FR-XRAY-2: colour per candidate answer, filler spans inline."""
    cand = _cand(1, 0.85, "um this is basically right")
    agent = _agent(2, Speaker.TECHNICAL, "Explain.")
    annotated = annotate([cand, agent], CFG, TUNING)
    first, second = annotated
    assert first.color is AnswerColor.GREEN
    assert first.quality == pytest.approx(0.85)
    text = cand.text
    spans = [text[s.start : s.end] for s in first.filler_spans]
    assert spans == ["um", "basically"]
    assert second.color is None
    assert second.filler_spans == []


def _words(text: str, gap: int = 0, dur: int = 500) -> list[WordTiming]:
    out: list[WordTiming] = []
    t = 0
    for w in text.split():
        out.append(WordTiming(word=w, start_ms=t, end_ms=t + dur, confidence=0.9))
        t += dur + gap
    return out


def test_summarize_metrics_on_known_fixture() -> None:
    """FR-XRAY-2: wpm 120, fillers counted, technical %, pause stats."""
    text = "um " + " ".join(f"w{i}" for i in range(89))  # 90 words, 1 filler
    cand = TranscriptTurn(
        seq=1,
        speaker=Speaker.CANDIDATE,
        phase=Phase.DSA,
        text=text,
        start_ms=0,
        end_ms=45_000,
        quality=0.6,
        technical=0.5,
        clarity=0.6,
        completeness=0.7,
        acoustic=0.8,
    )
    words = {1: _words(text)}
    m = summarize_metrics([cand], words, TUNING)
    assert m.pace_wpm == pytest.approx(120.0)
    assert m.filler_count == 1
    assert [(f.phrase, f.count) for f in m.fillers] == [("um", 1)]
    assert m.technical_accuracy_pct == pytest.approx(50.0)
    assert m.pace_target_min_wpm == TUNING.pace_target_min_wpm
    assert m.pace_target_max_wpm == TUNING.pace_target_max_wpm
    assert m.confidence_score == pytest.approx(0.8)
    assert m.pause_count == 0
    assert m.avg_pause_ms == 0.0
    assert m.longest_pause_ms == 0


def test_summarize_metrics_counts_pauses() -> None:
    text = "one two three"
    cand = TranscriptTurn(
        seq=1,
        speaker=Speaker.CANDIDATE,
        phase=Phase.DSA,
        text=text,
        start_ms=0,
        end_ms=3000,
        quality=0.5,
        technical=0.5,
        clarity=0.5,
        completeness=0.5,
        acoustic=0.5,
    )
    words = [
        WordTiming(word="one", start_ms=0, end_ms=400, confidence=1),
        WordTiming(word="two", start_ms=1400, end_ms=1800, confidence=1),
        WordTiming(word="three", start_ms=2000, end_ms=2400, confidence=1),
    ]
    m = summarize_metrics([cand], {1: words}, TUNING)
    assert m.pause_count == 1
    assert m.longest_pause_ms == 1000
    assert m.avg_pause_ms == pytest.approx(1000.0)


def test_summarize_metrics_empty_session_is_zero() -> None:
    m = summarize_metrics([], {}, TUNING)
    assert m.pace_wpm == 0.0
    assert m.filler_count == 0
    assert m.technical_accuracy_pct == 0.0
    assert m.confidence_score == 0.0
