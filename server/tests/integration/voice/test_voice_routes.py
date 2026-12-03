"""Integration: voice signaling routes via the real app (api_client_factory) with a fake
signaling port and fake interview (no WebRTC, no Pipecat). FR-VOICE-1, SECURITY §1 (404)."""

from __future__ import annotations

from tests.unit.voice.fakes import FakeInterview, FakeRuntimeFactory, FakeSignaling
from tests.unit.voice.test_voice_service import SPEECH

from mockos.modules.voice.application.pipeline_factory import PipelineFactory
from mockos.modules.voice.application.services import VoiceService
from mockos.modules.voice.application.turn import TurnConfig
from mockos.shared.di import ServiceRegistry
from mockos.shared.events import EventBus
from mockos.shared.types import SessionId, UserId, new_id

OFFER_BODY = {"sdp": "v=0 offer", "type": "offer"}


def _register(
    owner: UserId, session: SessionId, signaling: FakeSignaling, runtimes: FakeRuntimeFactory
):
    def register(registry: ServiceRegistry, bus: EventBus) -> None:
        svc = VoiceService(
            interview=FakeInterview(owner, session),
            signaling=signaling,
            pipeline_factory=PipelineFactory(runtimes),
            speech=SPEECH,
            turn=TurnConfig(host="t", turn_port=1, turns_port=2, ttl_s=60, secret="s"),
        )
        registry.register(VoiceService, svc)

    return register


async def test_offer_starts_pipeline_and_returns_answer(api_client_factory, auth_headers) -> None:
    """FR-VOICE-1: owner's SDP offer -> SDP answer with a pc_id; the pipeline starts."""
    owner = UserId(new_id())
    session = SessionId(new_id())
    signaling, runtimes = FakeSignaling(), FakeRuntimeFactory()
    async with api_client_factory(_register(owner, session, signaling, runtimes)) as client:
        resp = await client.post(
            f"/sessions/{session}/webrtc/offer", json=OFFER_BODY, headers=auth_headers(owner)
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["type"] == "answer"
    assert body["pc_id"] == "pc-1"
    assert len(runtimes.runtimes) == 1


async def test_another_users_session_offer_is_404(api_client_factory, auth_headers) -> None:
    """SECURITY §1: user B gets 404 for user A's session and nothing starts."""
    owner = UserId(new_id())
    session = SessionId(new_id())
    signaling, runtimes = FakeSignaling(), FakeRuntimeFactory()
    async with api_client_factory(_register(owner, session, signaling, runtimes)) as client:
        resp = await client.post(
            f"/sessions/{session}/webrtc/offer",
            json=OFFER_BODY,
            headers=auth_headers(UserId(new_id())),
        )
    assert resp.status_code == 404
    assert resp.json()["code"] == "not_found"
    assert runtimes.runtimes == []


async def test_ice_candidates_for_known_connection(api_client_factory, auth_headers) -> None:
    owner = UserId(new_id())
    session = SessionId(new_id())
    signaling, runtimes = FakeSignaling(), FakeRuntimeFactory()
    async with api_client_factory(_register(owner, session, signaling, runtimes)) as client:
        headers = auth_headers(owner)
        await client.post(f"/sessions/{session}/webrtc/offer", json=OFFER_BODY, headers=headers)
        ice = {
            "pc_id": "pc-1",
            "candidates": [
                {"candidate": "candidate:1 1 udp", "sdp_mid": "0", "sdp_mline_index": 0}
            ],
        }
        ok = await client.patch(f"/sessions/{session}/webrtc/offer", json=ice, headers=headers)
        other = await client.patch(
            f"/sessions/{session}/webrtc/offer", json=ice, headers=auth_headers(UserId(new_id()))
        )
    assert ok.status_code == 204
    assert other.status_code == 404
    assert len(signaling.ice) == 1


async def test_offer_without_auth_is_401(api_client_factory) -> None:
    owner = UserId(new_id())
    session = SessionId(new_id())
    async with api_client_factory(
        _register(owner, session, FakeSignaling(), FakeRuntimeFactory())
    ) as client:
        resp = await client.post(f"/sessions/{session}/webrtc/offer", json=OFFER_BODY)
    assert resp.status_code == 401
