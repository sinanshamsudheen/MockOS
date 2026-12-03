"""Evaluation repositories against Postgres (turn_scores, thought_events, reports)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import text

from mockos.modules.evaluation.domain.models import ThoughtEntry, TurnScore
from mockos.modules.evaluation.domain.report import (
    AnnotatedTurn,
    MomentOfLoss,
    Radar,
    RadarAxisValue,
    ReportMetrics,
    ReportNarrative,
    ReportRecord,
    TextSpan,
)
from mockos.modules.evaluation.persistence.repositories import (
    SqlReportStore,
    SqlThoughtStore,
    SqlTurnScoreStore,
)
from mockos.shared.db import SessionFactory
from mockos.shared.types import (
    AgentId,
    AnswerColor,
    JobStatus,
    Phase,
    SessionId,
    Speaker,
    ThoughtAgent,
    UserId,
    new_id,
)


async def _insert_session(sf: SessionFactory, user_id: UserId) -> SessionId:
    sid = SessionId(new_id())
    async with sf() as s:
        await s.execute(
            text(
                "INSERT INTO app.interview_sessions "
                "(id, user_id, mode, branch, status, config, company_slug) VALUES "
                "(:id, :uid, CAST('full_panel' AS app.interview_mode), "
                "CAST('cs' AS app.branch), CAST('ended' AS app.session_status), "
                "CAST('{}' AS jsonb), 'amazon')"
            ),
            {"id": sid, "uid": user_id},
        )
        await s.commit()
    return sid


def _score(sid: UUID, seq: int, quality: float) -> TurnScore:
    return TurnScore(
        session_id=sid,
        seq=seq,
        quality=quality,
        comfort=0.5,
        technical=0.6,
        clarity=0.7,
        completeness=0.8,
        acoustic_confidence=0.9,
        color=AnswerColor.GREEN,
        details={"rationale": "ok", "claims": [{"kind": "complexity", "claim": "O(n)"}]},
    )


async def test_turn_score_upsert_inserts_then_updates(clean_db: SessionFactory, make_user) -> None:  # type: ignore[no-untyped-def]
    """FR-EVAL-1: one score row per (session, seq); a re-score replaces it."""
    user = await make_user()
    sid = await _insert_session(clean_db, user)
    store = SqlTurnScoreStore(clean_db)
    await store.upsert(_score(sid, 2, 0.4))
    await store.upsert(_score(sid, 2, 0.9))
    await store.upsert(_score(sid, 1, 0.5))
    rows = await store.list_for_session(sid)
    assert [r.seq for r in rows] == [1, 2]
    assert rows[1].quality == pytest.approx(0.9)  # REAL column is float4
    assert rows[1].color is AnswerColor.GREEN
    assert rows[1].details["rationale"] == "ok"


async def test_thought_events_roundtrip_and_order_by_time(
    clean_db: SessionFactory, make_user
) -> None:  # type: ignore[no-untyped-def]
    """FR-EVAL-2: thought events persist with session-relative timestamps."""
    user = await make_user()
    sid = await _insert_session(clean_db, user)
    store = SqlThoughtStore(clean_db)
    await store.add(
        [
            ThoughtEntry(
                session_id=sid,
                t_ms=900,
                agent=ThoughtAgent.HR,
                kind="route",
                trigger="phase_owner",
                internal_reasoning="HR owns the phase",
                metrics={"comfort_at_trigger": 0.5},
            ),
            ThoughtEntry(
                session_id=sid,
                t_ms=300,
                agent=ThoughtAgent.STRESS,
                kind="interrupt",
                trigger="comfort_level_threshold",
                internal_reasoning="comfort high",
                target_claim="I think it's linear",
            ),
        ]
    )
    back = await store.list_for_session(sid)
    assert [e.t_ms for e in back] == [300, 900]
    assert back[0].agent is ThoughtAgent.STRESS
    assert back[0].target_claim == "I think it's linear"
    assert back[1].metrics == {"comfort_at_trigger": 0.5}


async def test_report_lifecycle_pending_result_share(clean_db: SessionFactory, make_user) -> None:  # type: ignore[no-untyped-def]
    """FR-XRAY-5/6: pending row, ready result with JSON payloads, share columns preserved."""
    user = await make_user()
    sid = await _insert_session(clean_db, user)
    store = SqlReportStore(clean_db)
    await store.save_pending(sid)
    pending = await store.get(sid)
    assert pending is not None
    assert pending.status is JobStatus.PENDING
    assert pending.share_token is None

    record = ReportRecord(
        session_id=sid,
        status=JobStatus.READY,
        metrics=ReportMetrics(
            confidence_score=0.8,
            filler_count=2,
            fillers=[],
            technical_accuracy_pct=60.0,
            pace_wpm=130.0,
            pace_wpm_variance=1.5,
            pace_target_min_wpm=120,
            pace_target_max_wpm=150,
            pause_count=1,
            avg_pause_ms=900.0,
            longest_pause_ms=900,
            hesitation_count=3,
        ),
        radar=Radar(
            axes=[
                RadarAxisValue(axis="technical_depth", score=0.6, baseline=0.5, justification="j")
            ],
            baseline_label="amazon profile",
        ),
        moment_of_loss=MomentOfLoss(
            seq=2,
            t_ms=9000,
            quality_before=0.9,
            quality_after=0.4,
            drop=0.5,
            sentence="I think so.",
            next_agent=AgentId.HR,
            next_agent_action="Tell me about a time.",
        ),
        narrative=ReportNarrative(summary="s", strengths=["a"], improvements=["b"]),
        annotated_transcript=[
            AnnotatedTurn(
                seq=2,
                speaker=Speaker.CANDIDATE,
                text="Um, I think so.",
                start_ms=0,
                end_ms=1000,
                phase=Phase.DSA,
                interrupted=False,
                color=AnswerColor.RED,
                quality=0.4,
                filler_spans=[TextSpan(start=0, end=2)],
            )
        ],
        history_incomplete=True,
    )
    await store.save_result(record)
    got = await store.get(sid)
    assert got is not None
    assert got.status is JobStatus.READY
    assert got.metrics is not None
    assert got.metrics.pace_wpm == 130.0
    assert got.history_incomplete is True
    assert got.moment_of_loss is not None
    assert got.moment_of_loss.next_agent is AgentId.HR
    assert got.annotated_transcript is not None
    assert got.annotated_transcript[0].filler_spans == [TextSpan(start=0, end=2)]

    await store.set_share(sid, "tok-abc", datetime(2026, 1, 2, tzinfo=UTC))
    await store.save_pending(sid)  # regeneration keeps the share columns
    shared = await store.get_by_share_token("tok-abc")
    assert shared is not None
    assert shared.session_id == sid
    assert shared.status is JobStatus.PENDING

    await store.set_share(sid, None, None)
    assert await store.get_by_share_token("tok-abc") is None


async def test_set_status_updates_existing_row(clean_db: SessionFactory, make_user) -> None:  # type: ignore[no-untyped-def]
    user = await make_user()
    sid = await _insert_session(clean_db, user)
    store = SqlReportStore(clean_db)
    await store.save_pending(sid)
    await store.set_status(sid, JobStatus.RUNNING)
    got = await store.get(sid)
    assert got is not None
    assert got.status is JobStatus.RUNNING
