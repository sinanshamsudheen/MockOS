"""Composition-root adapters map facades onto consumer ports (REPO_STRUCTURE §3.1.1)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from mockos.adapters import (
    GENERIC_RADAR_BASELINE,
    CompanyBaselinesFromCorpus,
    IceServersFromVoice,
    SessionDirectoryFromInterview,
    SessionGateFromInterview,
)
from mockos.modules.corpus.application.public import Company, CompanyProfile
from mockos.modules.interview.application.public import SessionAccess
from mockos.modules.voice.application.public import IceServerDto
from mockos.shared.types import (
    Branch,
    InterviewMode,
    Phase,
    SessionId,
    SessionStatus,
    UserId,
    new_id,
)


class _Voice:
    def mint_ice_servers(self, session_id: SessionId) -> list[IceServerDto]:
        return [IceServerDto(urls=["turn:x:3478"], username="u", credential="c")]

    def active_pipelines(self) -> int:
        return 0


class _Interview:
    def __init__(self, access: SessionAccess | None) -> None:
        self.access = access

    async def get_session_access(self, session_id: SessionId) -> SessionAccess | None:
        return self.access


class _Corpus:
    async def get_company(self, slug: str) -> Company | None:
        if slug != "amazon":
            return None
        return Company(
            slug="amazon",
            name="Amazon",
            tracks=["faang"],
            profile=CompanyProfile(radar_baseline={"cultural_fit": 0.9}),
        )


def _access() -> SessionAccess:
    return SessionAccess(
        session_id=SessionId(new_id()),
        user_id=UserId(new_id()),
        status=SessionStatus.ACTIVE,
        mode=InterviewMode.FULL_PANEL,
        company_slug="amazon",
        branch=Branch.CS,
        phase=Phase.CODING,
        session_ms=1234,
        created_at=datetime.now(UTC),
        corpus_eligible=False,
        claimed_complexity="O(n)",
    )


def test_ice_servers_adapter_copies_credentials() -> None:
    out = IceServersFromVoice(_Voice()).ice_servers_for(SessionId(new_id()))
    assert out[0].username == "u"
    assert out[0].urls == ["turn:x:3478"]


async def test_session_gate_adapter_maps_access() -> None:
    access = _access()
    info = await SessionGateFromInterview(_Interview(access)).get(access.session_id)
    assert info is not None
    assert info.phase is Phase.CODING
    assert info.claimed_complexity == "O(n)"
    assert await SessionGateFromInterview(_Interview(None)).get(access.session_id) is None


async def test_session_directory_adapter_maps_access() -> None:
    access = _access()
    meta = await SessionDirectoryFromInterview(_Interview(access)).get(access.session_id)
    assert meta is not None
    assert meta.user_id == access.user_id
    assert isinstance(meta.session_id, UUID)


async def test_company_baseline_merges_over_generic() -> None:
    adapter = CompanyBaselinesFromCorpus(_Corpus())
    amazon = await adapter.radar_baseline("amazon")
    assert amazon["cultural_fit"] == 0.9
    assert set(amazon) == set(GENERIC_RADAR_BASELINE)
    assert await adapter.radar_baseline(None) == GENERIC_RADAR_BASELINE


async def test_jwks_without_issuer_leaves_authentication_disabled() -> None:
    """SECURITY §1: no issuer means no iss check, so the verifier must not be registered."""
    from mockos.bootstrap import build_container
    from mockos.shared.auth import TokenVerifier
    from mockos.shared.config import Settings

    settings = Settings(
        APP_ENV="test",
        SUPABASE_JWKS_URL="https://example.invalid/jwks.json",
        _env_file=None,  # type: ignore[call-arg]
    )
    container = await build_container(settings)
    assert container.registry.maybe(TokenVerifier) is None  # type: ignore[type-abstract]
