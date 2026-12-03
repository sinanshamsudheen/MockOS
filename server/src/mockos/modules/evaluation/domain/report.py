"""X-Ray report building blocks (FR-XRAY-1..4, FR-GHOST-3). Pure; no I/O.

Everything here is deterministic. The only LLM output (narrative + radar justifications) is
merged in by the application layer through :func:`assemble_radar`, which always returns the
six axes in fixed order and falls back to :func:`deterministic_radar` for any missing axis.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from itertools import pairwise
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mockos.modules.evaluation.domain.metrics import (
    PhraseCount,
    combine,
    filler_counts,
    match_phrases,
    pace_variance,
    speech_stats,
    technical_accuracy_pct,
)
from mockos.modules.evaluation.domain.models import EvaluationTuning, WordTiming
from mockos.modules.evaluation.domain.scoring import ScoringConfig, color_for, is_quality_drop
from mockos.shared.types import AgentId, AnswerColor, JobStatus, Phase, Speaker

RadarAxisName = Literal[
    "technical_depth",
    "problem_decomposition",
    "communication_clarity",
    "pressure_handling",
    "cultural_fit",
    "structured_thinking",
]
RADAR_AXES: tuple[RadarAxisName, ...] = (
    "technical_depth",
    "problem_decomposition",
    "communication_clarity",
    "pressure_handling",
    "cultural_fit",
    "structured_thinking",
)
GENERIC_BASELINE_LABEL = "Generic baseline"
_SENTENCE = re.compile(r"[^.!?]+[.!?]*")


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class TranscriptTurn(_Frozen):
    """One transcript segment plus the evaluator facts recorded for it (candidate turns)."""

    seq: int
    speaker: Speaker
    phase: Phase
    text: str
    start_ms: int
    end_ms: int
    interrupted: bool = False
    quality: float | None = None
    technical: float | None = None
    clarity: float | None = None
    completeness: float | None = None
    acoustic: float | None = None


class TextSpan(_Frozen):
    start: int
    end: int


class AnnotatedTurn(_Frozen):
    seq: int
    speaker: Speaker
    text: str
    start_ms: int
    end_ms: int
    phase: Phase
    interrupted: bool
    color: AnswerColor | None = None
    quality: float | None = None
    filler_spans: list[TextSpan] = Field(default_factory=list)


class MomentOfLoss(_Frozen):
    seq: int
    t_ms: int
    quality_before: float
    quality_after: float
    drop: float
    sentence: str
    next_agent: AgentId | None
    next_agent_action: str | None


class ReportNarrative(_Frozen):
    summary: str
    strengths: list[str]
    improvements: list[str]


class ReportMetrics(_Frozen):
    confidence_score: float
    filler_count: int
    fillers: list[PhraseCount]
    technical_accuracy_pct: float
    pace_wpm: float
    pace_wpm_variance: float
    pace_target_min_wpm: int
    pace_target_max_wpm: int
    pause_count: int
    avg_pause_ms: float
    longest_pause_ms: int
    hesitation_count: int


class RadarJudgement(_Frozen):
    axis: RadarAxisName
    score: float = Field(ge=0, le=1)
    justification: str


class RadarAxisValue(_Frozen):
    axis: RadarAxisName
    score: float
    baseline: float
    justification: str


class Radar(_Frozen):
    axes: list[RadarAxisValue]
    baseline_label: str


def _as_agent(speaker: Speaker) -> AgentId | None:
    return AgentId(speaker.value) if speaker.value in {a.value for a in AgentId} else None


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _quality(turn: TranscriptTurn) -> float:
    """Quality of a turn already filtered by :func:`_scored`."""
    return turn.quality if turn.quality is not None else 0.0


def _candidates(turns: Sequence[TranscriptTurn]) -> list[TranscriptTurn]:
    return [t for t in turns if t.speaker is Speaker.CANDIDATE]


def _scored(turns: Sequence[TranscriptTurn]) -> list[TranscriptTurn]:
    return [t for t in _candidates(turns) if t.quality is not None]


def coverage_ratio(expected: int, annotated: int) -> float:
    """FR-GHOST-3 coverage: share of expected events that carry an annotation."""
    if expected <= 0:
        return 1.0
    return min(1.0, annotated / expected)


def quality_drop_seqs(turns: Sequence[TranscriptTurn], cfg: ScoringConfig) -> list[int]:
    """Seqs of candidate turns whose quality dropped by at least the configured threshold."""
    scored = _scored(turns)
    return [
        cur.seq
        for prev, cur in pairwise(scored)
        if cur.quality is not None and is_quality_drop(prev.quality, cur.quality, cfg)
    ]


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE.findall(text) if s.strip()]


def _most_flagged_sentence(text: str, flag_phrases: Sequence[str]) -> str:
    sentences = split_sentences(text)
    if not sentences:
        return text.strip()
    # max() keeps the first maximal element, so ties resolve to the earliest sentence.
    return max(sentences, key=lambda s: len(match_phrases(s, flag_phrases)))


def find_moment_of_loss(
    turns: Sequence[TranscriptTurn],
    flag_phrases: Sequence[str],
    next_action_max_chars: int,
) -> MomentOfLoss | None:
    """FR-XRAY-4: the largest single-turn drop between consecutive scored candidate turns."""
    scored = _scored(turns)
    worst: tuple[TranscriptTurn, TranscriptTurn] | None = None
    worst_delta = 0.0
    for prev, cur in pairwise(scored):
        delta = _quality(cur) - _quality(prev)
        if delta < worst_delta:
            worst_delta = delta
            worst = (prev, cur)
    if worst is None:
        return None
    prev, cur = worst
    index = next(i for i, t in enumerate(turns) if t is cur)
    following = next((t for t in turns[index + 1 :] if t.speaker is not Speaker.CANDIDATE), None)
    action = None
    if following is not None:
        action = following.text.strip()[:next_action_max_chars]
    return MomentOfLoss(
        seq=cur.seq,
        t_ms=cur.end_ms,
        quality_before=_quality(prev),
        quality_after=_quality(cur),
        drop=_quality(prev) - _quality(cur),
        sentence=_most_flagged_sentence(cur.text, flag_phrases),
        next_agent=_as_agent(following.speaker) if following is not None else None,
        next_agent_action=action,
    )


def deterministic_radar(turns: Sequence[TranscriptTurn]) -> dict[RadarAxisName, RadarJudgement]:
    """Fallback six-axis scores derived only from the turn scores (no LLM)."""
    scored = _scored(turns)
    qualities = [t.quality for t in scored if t.quality is not None]
    overall_quality = _mean(qualities)
    technical = [t.technical for t in scored if t.technical is not None]
    clarity = [t.clarity for t in scored if t.clarity is not None]
    completeness = [t.completeness for t in scored if t.completeness is not None]
    after_stress = [
        cur.quality
        for prev, cur in pairwise(turns)
        if prev.speaker is Speaker.STRESS
        and cur.speaker is Speaker.CANDIDATE
        and cur.quality is not None
    ]
    hr_quality = [t.quality for t in scored if t.phase is Phase.HR and t.quality is not None]
    structured = [
        (t.clarity + t.completeness) / 2
        for t in scored
        if t.clarity is not None and t.completeness is not None
    ]
    values: dict[RadarAxisName, tuple[float, str]] = {
        "technical_depth": (_mean(technical), "mean technical accuracy of scored answers"),
        "problem_decomposition": (_mean(completeness), "mean completeness of scored answers"),
        "communication_clarity": (_mean(clarity), "mean clarity of scored answers"),
        "pressure_handling": (
            _mean(after_stress) if after_stress else overall_quality,
            "quality of answers given right after a stress question",
        ),
        "cultural_fit": (
            _mean(hr_quality) if hr_quality else overall_quality,
            "quality of answers in the HR phase",
        ),
        "structured_thinking": (_mean(structured), "mean of clarity and completeness"),
    }
    return {
        axis: RadarJudgement(
            axis=axis,
            score=min(1.0, max(0.0, score)),
            justification=f"Deterministic estimate: {reason}.",
        )
        for axis, (score, reason) in values.items()
    }


def assemble_radar(
    judgements: Sequence[RadarJudgement],
    fallback: Mapping[RadarAxisName, RadarJudgement],
    baseline: Mapping[str, float],
    default_baseline: float,
    baseline_label: str,
) -> Radar:
    """Six axes in fixed order: first LLM judgement per axis, else the deterministic one."""
    first: dict[str, RadarJudgement] = {}
    for judgement in judgements:
        first.setdefault(judgement.axis, judgement)
    axes = []
    for axis in RADAR_AXES:
        chosen = first.get(axis) or fallback[axis]
        axes.append(
            RadarAxisValue(
                axis=axis,
                score=chosen.score,
                baseline=baseline.get(axis, default_baseline),
                justification=chosen.justification,
            )
        )
    return Radar(axes=axes, baseline_label=baseline_label)


def annotate(
    turns: Sequence[TranscriptTurn], cfg: ScoringConfig, tuning: EvaluationTuning
) -> list[AnnotatedTurn]:
    """Transcript snapshot for the report: colours on candidate answers, filler spans."""
    out: list[AnnotatedTurn] = []
    for turn in turns:
        is_candidate = turn.speaker is Speaker.CANDIDATE
        color = color_for(turn.quality, cfg) if is_candidate and turn.quality is not None else None
        spans = (
            [
                TextSpan(start=s.start, end=s.end)
                for s in match_phrases(turn.text, tuning.filler_phrases)
            ]
            if is_candidate
            else []
        )
        out.append(
            AnnotatedTurn(
                seq=turn.seq,
                speaker=turn.speaker,
                text=turn.text,
                start_ms=turn.start_ms,
                end_ms=turn.end_ms,
                phase=turn.phase,
                interrupted=turn.interrupted,
                color=color,
                quality=turn.quality if is_candidate else None,
                filler_spans=spans,
            )
        )
    return out


def summarize_metrics(
    turns: Sequence[TranscriptTurn],
    words_by_seq: Mapping[int, Sequence[WordTiming]],
    tuning: EvaluationTuning,
) -> ReportMetrics:
    """FR-XRAY-2 deterministic metrics over all candidate turns of the session."""
    candidates = _candidates(turns)
    speech = combine([speech_stats(words_by_seq.get(t.seq, []), tuning) for t in candidates])
    fillers = filler_counts(
        [s for t in candidates for s in match_phrases(t.text, tuning.filler_phrases)]
    )
    technical = [t.technical for t in candidates if t.technical is not None]
    acoustic = [t.acoustic for t in candidates if t.acoustic is not None]
    pauses = speech.pauses_ms
    return ReportMetrics(
        confidence_score=_mean(acoustic),
        filler_count=sum(f.count for f in fillers),
        fillers=fillers,
        technical_accuracy_pct=technical_accuracy_pct(technical),
        pace_wpm=speech.wpm,
        pace_wpm_variance=pace_variance(speech),
        pace_target_min_wpm=tuning.pace_target_min_wpm,
        pace_target_max_wpm=tuning.pace_target_max_wpm,
        pause_count=len(pauses),
        avg_pause_ms=_mean([float(p) for p in pauses]),
        longest_pause_ms=max(pauses, default=0),
        hesitation_count=speech.hesitations,
    )


class ReportRecord(_Frozen):
    """Persisted X-Ray report (``app.reports``).

    ``history_incomplete`` is stored inside the ``metrics`` JSONB envelope (no column exists).
    """

    session_id: UUID
    status: JobStatus
    metrics: ReportMetrics | None = None
    radar: Radar | None = None
    moment_of_loss: MomentOfLoss | None = None
    narrative: ReportNarrative | None = None
    annotated_transcript: list[AnnotatedTurn] | None = None
    history_incomplete: bool = False
    share_token: str | None = None
    shared_at: datetime | None = None
