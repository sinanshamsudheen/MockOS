"""Composition-root adapters: implement consumer-owned ports over other modules' public
facades (REPO_STRUCTURE.md §3.1.1). Only ``bootstrap.py`` imports this module."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from mockos.modules.agents.application.public import (
    AgentsFacade,
    CandidateProfileResult,
    ContributionAssessmentResult,
    ReportNarrativeResult,
    ScrubbedText,
    ThoughtExplanation,
    TurnScoreResult,
)
from mockos.modules.code_exec.application.ports import SessionGateInfo
from mockos.modules.corpus.application.public import Company
from mockos.modules.evaluation.application.ports import SessionMeta
from mockos.modules.identity.application.ports import ParsedResume
from mockos.modules.identity.application.public import IdentityFacade
from mockos.modules.interview.application.ports import IceServerConfig
from mockos.modules.interview.application.public import SessionAccess
from mockos.modules.voice.application.public import IceServerDto, VoiceFacade
from mockos.shared.errors import ServiceUnavailableError
from mockos.shared.types import SessionId, UserId

GENERIC_RADAR_BASELINE: dict[str, float] = {
    "technical_depth": 0.6,
    "problem_decomposition": 0.6,
    "communication_clarity": 0.6,
    "pressure_handling": 0.6,
    "cultural_fit": 0.6,
    "structured_thinking": 0.6,
}


class _AccessSource(Protocol):
    """The slice of ``InterviewFacade`` the adapters need."""

    async def get_session_access(self, session_id: SessionId) -> SessionAccess | None: ...


class _CompanySource(Protocol):
    """The slice of ``CorpusFacade`` the adapters need."""

    async def get_company(self, slug: str) -> Company | None: ...


class IceServersFromVoice:
    """interview ``IceServerProvider`` over ``VoiceFacade.mint_ice_servers``."""

    def __init__(self, voice: VoiceFacade) -> None:
        self._voice = voice

    def ice_servers_for(self, session_id: SessionId) -> list[IceServerConfig]:
        return [
            IceServerConfig(urls=s.urls, username=s.username, credential=s.credential)
            for s in self._voice.mint_ice_servers(session_id)
        ]


class SessionGateFromInterview:
    """code_exec ``SessionGate`` over ``InterviewFacade.get_session_access``."""

    def __init__(self, interview: _AccessSource) -> None:
        self._interview = interview

    async def get(self, session_id: SessionId) -> SessionGateInfo | None:
        a = await self._interview.get_session_access(session_id)
        if a is None:
            return None
        return SessionGateInfo(
            session_id=a.session_id,
            user_id=a.user_id,
            status=a.status,
            phase=a.phase,
            session_ms=a.session_ms,
            claimed_complexity=a.claimed_complexity,
        )


class SessionDirectoryFromInterview:
    """evaluation ``SessionDirectory`` over ``InterviewFacade.get_session_access``."""

    def __init__(self, interview: _AccessSource) -> None:
        self._interview = interview

    async def get(self, session_id: SessionId) -> SessionMeta | None:
        a = await self._interview.get_session_access(session_id)
        if a is None:
            return None
        return SessionMeta(
            session_id=a.session_id,
            user_id=a.user_id,
            mode=a.mode,
            company_slug=a.company_slug,
            branch=a.branch,
            status=a.status,
            created_at=a.created_at,
        )


class CandidateNamesFromIdentity:
    def __init__(self, identity: IdentityFacade) -> None:
        self._identity = identity

    async def first_name(self, user_id: UserId) -> str | None:
        return await self._identity.first_name(user_id)


class CompanyBaselinesFromCorpus:
    def __init__(self, corpus: _CompanySource) -> None:
        self._corpus = corpus

    async def radar_baseline(self, company_slug: str | None) -> dict[str, float]:
        if company_slug:
            company = await self._corpus.get_company(company_slug)
            if company is not None and company.profile.radar_baseline:
                return {**GENERIC_RADAR_BASELINE, **company.profile.radar_baseline}
        return dict(GENERIC_RADAR_BASELINE)


class GiftCodesFromIdentity:
    """corpus ``GiftCodeIssuer`` over ``IdentityFacade.issue_gift_code``."""

    def __init__(self, identity: IdentityFacade) -> None:
        self._identity = identity

    async def issue(self, issuer_id: UserId, contribution_id: UUID) -> str:
        return await self._identity.issue_gift_code(issuer_id, contribution_id)


class ResumeParserFromAgents:
    """identity ``ResumeParser`` over ``AgentsFacade.parse_resume``."""

    def __init__(self, agents: AgentsFacade) -> None:
        self._agents = agents

    async def parse(self, resume_text: str) -> ParsedResume:
        result = await self._agents.parse_resume(resume_text)
        return ParsedResume.model_validate(result.model_dump())


# --- late binding (breaks construction cycles; set once in bootstrap) -------------------


class LateInterview:
    """``get_session_access`` proxy for consumers built before ``InterviewService``."""

    def __init__(self) -> None:
        self.target: _AccessSource | None = None

    async def get_session_access(self, session_id: SessionId) -> SessionAccess | None:
        if self.target is None:
            raise ServiceUnavailableError("interview not wired")
        return await self.target.get_session_access(session_id)


class LateVoice:
    """``VoiceFacade`` proxy for interview's ICE port (voice is built after interview)."""

    def __init__(self) -> None:
        self.target: VoiceFacade | None = None

    def mint_ice_servers(self, session_id: SessionId) -> list[IceServerDto]:
        if self.target is None:
            raise ServiceUnavailableError("voice not wired")
        return self.target.mint_ice_servers(session_id)

    def active_pipelines(self) -> int:
        return 0 if self.target is None else self.target.active_pipelines()


# --- degraded providers when a third-party key/URL is not configured --------------------


class _Unavailable:
    def __init__(self, what: str) -> None:
        self._what = what

    def _fail(self) -> ServiceUnavailableError:
        return ServiceUnavailableError(f"{self._what} is not configured")


class UnavailableResumeStorage(_Unavailable):
    async def upload(self, path: str, data: bytes) -> None:
        raise self._fail()

    async def remove(self, paths: list[str]) -> None:
        raise self._fail()


class UnavailableAuthAdmin(_Unavailable):
    async def delete_user(self, user_id: UserId) -> None:
        raise self._fail()


class UnavailableEmbedder(_Unavailable):
    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        raise self._fail()


class UnavailableStructuredLlm(_Unavailable):
    """Structured LLM calls fail fast (callers degrade: fallback narrative, no scores)."""

    async def score_turn(self, prompt: str) -> TurnScoreResult:
        raise self._fail()

    async def explain_thought(self, prompt: str) -> ThoughtExplanation:
        raise self._fail()

    async def write_report(self, prompt: str) -> ReportNarrativeResult:
        raise self._fail()

    async def parse_resume(self, prompt: str) -> CandidateProfileResult:
        raise self._fail()

    async def assess_contribution(self, prompt: str) -> ContributionAssessmentResult:
        raise self._fail()

    async def scrub_pii(self, prompt: str) -> ScrubbedText:
        raise self._fail()
