"""voice routes: SmallWebRTC signaling for a session's pipeline."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from mockos.modules.voice.api.schemas import WebRtcAnswer, WebRtcIceCandidates, WebRtcOffer
from mockos.modules.voice.application.ports import (
    IceCandidateIn,
    IceCandidatesRequest,
    OfferRequest,
)
from mockos.modules.voice.application.services import VoiceService
from mockos.shared.auth import CurrentUser
from mockos.shared.di import service
from mockos.shared.errors import problem_responses
from mockos.shared.types import SessionId

router = APIRouter(tags=["voice"], responses=problem_responses(401, 404, 409, 422, 501))


@router.post("/sessions/{session_id}/webrtc/offer", responses=problem_responses(503))
async def voice_create_webrtc_offer(
    user: CurrentUser,
    session_id: UUID,
    body: WebRtcOffer,
    svc: Annotated[VoiceService, Depends(service(VoiceService))],
) -> WebRtcAnswer:
    """SDP offer -> SDP answer. Starts (or renegotiates/reconnects) the session pipeline.
    Bound to the session owner."""
    answer = await svc.create_offer(
        user.user_id,
        SessionId(session_id),
        OfferRequest(
            sdp=body.sdp,
            type=body.type,
            pc_id=body.pc_id,
            restart_pc=body.restart_pc,
            request_data=body.request_data,
        ),
    )
    return WebRtcAnswer(sdp=answer.sdp, type=answer.type, pc_id=answer.pc_id)


@router.patch("/sessions/{session_id}/webrtc/offer", status_code=status.HTTP_204_NO_CONTENT)
async def voice_add_ice_candidates(
    user: CurrentUser,
    session_id: UUID,
    body: WebRtcIceCandidates,
    svc: Annotated[VoiceService, Depends(service(VoiceService))],
) -> Response:
    """Trickle ICE candidates for an existing peer connection."""
    await svc.add_ice_candidates(
        user.user_id,
        SessionId(session_id),
        IceCandidatesRequest(
            pc_id=body.pc_id,
            candidates=[
                IceCandidateIn(
                    candidate=c.candidate, sdp_mid=c.sdp_mid, sdp_mline_index=c.sdp_mline_index
                )
                for c in body.candidates
            ],
        ),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
