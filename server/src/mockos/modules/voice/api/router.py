"""voice routes: SmallWebRTC signaling for a session's pipeline."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, status

from mockos.modules.voice.api.schemas import WebRtcAnswer, WebRtcIceCandidates, WebRtcOffer
from mockos.shared.auth import CurrentUser
from mockos.shared.errors import NotImplementedYetError, problem_responses

router = APIRouter(tags=["voice"], responses=problem_responses(401, 404, 409, 422, 501))


@router.post("/sessions/{session_id}/webrtc/offer", responses=problem_responses(503))
async def voice_create_webrtc_offer(
    user: CurrentUser, session_id: UUID, body: WebRtcOffer
) -> WebRtcAnswer:
    """SDP offer -> SDP answer. Starts (or renegotiates/reconnects) the session pipeline.
    Bound to the session owner."""
    raise NotImplementedYetError


@router.patch("/sessions/{session_id}/webrtc/offer", status_code=status.HTTP_204_NO_CONTENT)
async def voice_add_ice_candidates(
    user: CurrentUser, session_id: UUID, body: WebRtcIceCandidates
) -> None:
    """Trickle ICE candidates for an existing peer connection."""
    raise NotImplementedYetError
