"""Evaluation HTTP routes over the real service and Postgres repositories."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

import httpx
import jwt
import pytest
from sqlalchemy import text

from mockos.modules.agents.application import public as agents_pub
from mockos.modules.evaluation.api import router as evaluation_router
from mockos.modules.evaluation.application.ports import SessionMeta
from mockos.modules.evaluation.application.services import EvaluationService
from mockos.modules.evaluation.domain.models import EvaluationTuning
from mockos.modules.evaluation.domain.report import RADAR_AXES
from mockos.modules.evaluation.domain.scoring import ScoringConfig
from mockos.modules.evaluation.persistence.repositories import (
    SqlReportStore,
    SqlThoughtStore,
    SqlTurnScoreStore,
)
from mockos.shared.config import Settings
from mockos.shared.db import SessionFactory
from mockos.shared.events import EventBus
from mockos.shared.ratelimit import limiter
from mockos.shared.tasks import supervisor
from mockos.shared.types import (
    AnswerColor,
    Branch,
    InterviewMode,
    Phase,
    SessionId,
    SessionStatus,
    Speaker,
    ThoughtAgent,
    UserId,
    new_id,
)

FRONTEND = "https://app.example.test"
ClientFactory = Callable[..., Any]


class _Agents:
    async def score_turn(self, data: agents_pub.TurnScoreInput) -> agents_pub.TurnScoreResult:
        return agents_pub.TurnScoreResult(
            technical_accuracy=0.9,
            communication_clarity=0.9,
            completeness=0.9,
            confidence_signal=0.9,
            color=AnswerColor.GREEN,
            rationale="fine",
        )

    async def explain_thought(
        self, data: agents_pub.ThoughtExplainInput
    ) -> agents_pub.ThoughtExplanation:
        return agents_pub.ThoughtExplanation(kind="pivot", trigger="t", internal_reasoning="r")

    async def write_report(
        self, data: agents_pub.ReportWriterInput
    ) -> agents_pub.ReportNarrativeResult:
        return agents_pub.ReportNarrativeResult(
            summary="s",
            strengths=[],
            improvements=[],
            radar=[agents_pub.RadarScore(axis=a, score=0.5, justification="j") for a in RADAR_AXES],
        )


class _Names:
    async def first_name(self, user_id: UserId) -> str | None:
        return "Asha"


class _Baselines:
    async def radar_baseline(self, company_slug: str | None) -> dict[str, float]:
        return {}


class _SqlSessions:
    """Reads ``app.interview_sessions`` directly (stands in for the interview adapter)."""

    def __init__(self, sf: SessionFactory) -> None:
        self._sf = sf

    async def get(self, session_id: SessionId) -> SessionMeta | None:
        async with self._sf() as s:
            row = (
                await s.execute(
                    text(
                        "SELECT id, user_id, mode, company_slug, branch, status, created_at "
                        "FROM app.interview_sessions WHERE id = :id"
                    ),
                    {"id": session_id},
                )
            ).one_or_none()
        if row is None:
            return None
        return SessionMeta(
            session_id=row.id,
            user_id=row.user_id,
            mode=InterviewMode(row.mode),
            company_slug=row.company_slug,
            branch=Branch(row.branch),
            status=SessionStatus(row.status),
            created_at=row.created_at,
        )


def _service(sf: SessionFactory, bus: EventBus) -> EvaluationService:
    return EvaluationService(
        turn_scores=SqlTurnScoreStore(sf),
        thoughts=SqlThoughtStore(sf),
        reports=SqlReportStore(sf),
        sessions=_SqlSessions(sf),
        names=_Names(),
        baselines=_Baselines(),
        agents=_Agents(),
        bus=bus,
        scoring=ScoringConfig(),
        tuning=EvaluationTuning(),
        frontend_url=FRONTEND,
        report_deadline_s=5.0,
    )


async def _session(sf: SessionFactory, user_id: UserId) -> SessionId:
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


def _report_request(sid: SessionId, user_id: UserId) -> Any:
    from mockos.modules.evaluation.application import public as pub

    return pub.ReportRequest(
        session_id=sid,
        user_id=user_id,
        mode=InterviewMode.FULL_PANEL,
        company_slug="amazon",
        branch=Branch.CS,
        transcript=[
            pub.ReportTurn(
                seq=1,
                speaker=Speaker.TECHNICAL,
                text="Explain.",
                start_ms=0,
                end_ms=1000,
                phase=Phase.DSA,
                interrupted=False,
            ),
            pub.ReportTurn(
                seq=2,
                speaker=Speaker.CANDIDATE,
                text="Um, a heap.",
                start_ms=1000,
                end_ms=3000,
                phase=Phase.DSA,
                interrupted=False,
                words=[
                    pub.Word(word="Um,", start_ms=1000, end_ms=1200, confidence=0.9),
                    pub.Word(word="a", start_ms=1500, end_ms=1600, confidence=0.9),
                    pub.Word(word="heap.", start_ms=1700, end_ms=2000, confidence=0.9),
                ],
            ),
        ],
    )


def _register(sf: SessionFactory) -> Callable[[Any, EventBus], None]:
    def _do(registry: Any, bus: EventBus) -> None:
        registry.register(EvaluationService, _service(sf, bus))

    return _do


async def test_report_requires_authentication(
    api_client_factory: ClientFactory, clean_db: SessionFactory
) -> None:
    """Unauthenticated requests get 401 on every owned endpoint."""
    sid = UUID(int=1)
    async with api_client_factory(_register(clean_db)) as client:
        for method, path in [
            ("GET", f"/reports/{sid}"),
            ("GET", f"/reports/{sid}/ghost"),
            ("POST", f"/reports/{sid}/share"),
            ("DELETE", f"/reports/{sid}/share"),
        ]:
            response = await client.request(method, path)
            assert response.status_code == 401, path


async def test_owner_sees_pending_report_before_generation(
    api_client_factory: ClientFactory,
    clean_db: SessionFactory,
    make_user: Callable[[], Any],
    auth_headers: Callable[[UUID], dict[str, str]],
) -> None:
    """The report is pending until generation starts (owner sees 200 pending)."""
    user = await make_user()
    sid = await _session(clean_db, user)
    async with api_client_factory(_register(clean_db)) as client:
        response = await client.get(f"/reports/{sid}", headers=auth_headers(user))
    assert response.status_code == 200
    assert response.json()["status"] == "pending"


async def test_other_user_gets_404_on_every_owned_endpoint(
    api_client_factory: ClientFactory,
    clean_db: SessionFactory,
    make_user: Callable[[], Any],
    auth_headers: Callable[[UUID], dict[str, str]],
) -> None:
    """SECURITY.md §1: user B cannot read or change user A's report, ghost or share."""
    owner = await make_user()
    intruder = await make_user()
    sid = await _session(clean_db, owner)
    headers = auth_headers(intruder)
    async with api_client_factory(_register(clean_db)) as client:
        assert (await client.get(f"/reports/{sid}", headers=headers)).status_code == 404
        assert (await client.get(f"/reports/{sid}/ghost", headers=headers)).status_code == 404
        assert (await client.post(f"/reports/{sid}/share", headers=headers)).status_code == 404
        assert (await client.delete(f"/reports/{sid}/share", headers=headers)).status_code == 404


async def test_share_before_ready_is_conflict(
    api_client_factory: ClientFactory,
    clean_db: SessionFactory,
    make_user: Callable[[], Any],
    auth_headers: Callable[[UUID], dict[str, str]],
) -> None:
    user = await make_user()
    sid = await _session(clean_db, user)
    async with api_client_factory(_register(clean_db)) as client:
        response = await client.post(f"/reports/{sid}/share", headers=auth_headers(user))
    assert response.status_code == 409


async def test_share_lifecycle_and_public_view_without_pii(
    api_client_factory: ClientFactory,
    clean_db: SessionFactory,
    make_user: Callable[[], Any],
    auth_headers: Callable[[UUID], dict[str, str]],
) -> None:
    """FR-XRAY-6 / NFR-PRIV-1: create, public read without PII, revoke, then 404."""
    user = await make_user()
    sid = await _session(clean_db, user)
    service = _service(clean_db, EventBus())
    await service.start_report(_report_request(sid, user))
    await supervisor().drain()
    headers = auth_headers(user)
    async with api_client_factory(_register(clean_db)) as client:
        created = await client.post(f"/reports/{sid}/share", headers=headers)
        assert created.status_code == 201
        share = created.json()
        token = share["url"].rsplit("/share/", 1)[1]
        assert share["url"] == f"{FRONTEND}/share/{token}"
        again = await client.post(f"/reports/{sid}/share", headers=headers)
        assert again.json()["url"] == share["url"]

        public = await client.get(f"/share/{token}")  # no Authorization header
        assert public.status_code == 200
        body = public.json()
        assert body["candidate_first_name"] == "Asha"
        assert body["status"] == "ready"
        assert str(user) not in public.text
        assert "email" not in body
        assert "user_id" not in body
        assert "college" not in body
        assert body["annotated_transcript"] is None  # spoken text may contain PII

        revoked = await client.delete(f"/reports/{sid}/share", headers=headers)
        assert revoked.status_code == 204
        gone = await client.get(f"/share/{token}")
        assert gone.status_code == 404
        report = await client.get(f"/reports/{sid}", headers=headers)
        assert report.json()["shared"] is False


async def test_report_and_ghost_after_generation(
    api_client_factory: ClientFactory,
    clean_db: SessionFactory,
    make_user: Callable[[], Any],
    auth_headers: Callable[[UUID], dict[str, str]],
) -> None:
    """FR-XRAY-1..4 and FR-GHOST-1..2 over HTTP with the real persistence."""
    user = await make_user()
    sid = await _session(clean_db, user)
    service = _service(clean_db, EventBus())
    await service.score_turn(_score_request(sid))
    await service.start_report(_report_request(sid, user))
    await service.record_thought(_thought(sid, ThoughtAgent.TECHNICAL, 1500))
    await supervisor().drain()
    headers = auth_headers(user)
    async with api_client_factory(_register(clean_db)) as client:
        report = (await client.get(f"/reports/{sid}", headers=headers)).json()
        ghost = (await client.get(f"/reports/{sid}/ghost", headers=headers)).json()
    assert report["status"] == "ready"
    assert len(report["radar"]["axes"]) == 6
    assert [a["axis"] for a in report["radar"]["axes"]] == list(RADAR_AXES)
    assert report["metrics"]["filler_count"] == 1
    assert report["annotated_transcript"][1]["color"] == "green"
    assert ghost["thought_events"][0]["kind"] == "pivot"
    assert ghost["moment_of_loss_t_ms"] is None
    assert len(ghost["transcript"]) == 2


def _score_request(sid: SessionId) -> Any:
    from mockos.modules.evaluation.application import public as pub

    return pub.ScoreTurnRequest(
        session_id=sid,
        seq=2,
        mode=InterviewMode.FULL_PANEL,
        phase=Phase.DSA,
        text="Um, a heap.",
        question_text="Explain.",
        start_ms=1000,
        end_ms=3000,
        words=[],
        reference_notes=[],
        previous_quality=None,
    )


def _thought(sid: SessionId, agent: ThoughtAgent, t_ms: int) -> Any:
    from mockos.modules.evaluation.application import public as pub

    return pub.ThoughtRecord(
        session_id=sid,
        t_ms=t_ms,
        agent=agent,
        kind="pivot",
        trigger="probe",
        internal_reasoning="asked a follow-up",
    )


async def test_share_view_is_unavailable_for_unknown_token(
    api_client_factory: ClientFactory, clean_db: SessionFactory
) -> None:
    async with api_client_factory(_register(clean_db)) as client:
        response: httpx.Response = await client.get("/share/does-not-exist")
    assert response.status_code == 404


async def test_share_views_are_rate_limited_per_client_ip_not_per_token(
    api_client_factory: ClientFactory,
    clean_db: SessionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SECURITY §3: share views are limited by client IP. A forged bearer `sub` must not
    give each request its own bucket (the unverified claim is never trusted on this route)."""
    tight = Settings(APP_ENV="test", RATE_LIMIT_SHARE_VIEWS="1/minute", _env_file=None)  # type: ignore[call-arg]
    monkeypatch.setattr(evaluation_router, "get_settings", lambda: tight)
    limiter.reset()
    try:
        async with api_client_factory(_register(clean_db)) as client:
            limiter.enabled = True
            statuses = []
            for _ in range(2):
                forged = jwt.encode({"sub": str(uuid4())}, "not-the-key", algorithm="HS256")
                r = await client.get(
                    "/share/unknown-token", headers={"Authorization": f"Bearer {forged}"}
                )
                statuses.append(r.status_code)
    finally:
        limiter.enabled = False
        limiter.reset()
    assert statuses == [404, 429]
