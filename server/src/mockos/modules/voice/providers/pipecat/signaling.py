"""SmallWebRTC signaling adapter (``SignalingPort``) over Pipecat's request handler.

Pipecat's handler takes its ICE servers at construction, and TURN credentials are per session,
so each new peer connection gets its own handler. Handlers are indexed by ``pc_id`` for
renegotiation and trickle ICE.
"""

from __future__ import annotations

from collections.abc import Sequence

from aiortc import RTCIceServer
from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
from pipecat.transports.smallwebrtc.request_handler import (
    IceCandidate,
    SmallWebRTCPatchRequest,
    SmallWebRTCRequest,
    SmallWebRTCRequestHandler,
)

from mockos.modules.voice.application.ports import (
    IceCandidateIn,
    OfferAnswer,
    OfferRequest,
    PeerConnectedCallback,
)
from mockos.modules.voice.application.public import IceServerDto
from mockos.shared.errors import NotFoundError, ServiceUnavailableError


class SmallWebRtcSignaling:
    def __init__(self) -> None:
        self._handlers: dict[str, SmallWebRTCRequestHandler] = {}

    async def handle_offer(
        self,
        request: OfferRequest,
        ice_servers: Sequence[IceServerDto],
        on_new_connection: PeerConnectedCallback,
    ) -> OfferAnswer:
        handler = self._handlers.get(request.pc_id) if request.pc_id else None
        if handler is None:
            handler = SmallWebRTCRequestHandler(
                ice_servers=[
                    RTCIceServer(
                        urls=list(s.urls),
                        username=s.username,
                        credential=s.credential,
                    )
                    for s in ice_servers
                ]
            )

        async def on_connection(connection: SmallWebRTCConnection) -> None:
            self._handlers[connection.pc_id] = handler
            await on_new_connection(connection.pc_id, connection)

        result = await handler.handle_web_request(
            SmallWebRTCRequest(
                sdp=request.sdp,
                type=request.type,
                pc_id=request.pc_id,
                restart_pc=request.restart_pc,
                request_data=request.request_data,
            ),
            on_connection,
        )
        if result is None:
            raise ServiceUnavailableError("peer connection could not be negotiated")
        return OfferAnswer(sdp=str(result["sdp"]), type="answer", pc_id=str(result["pc_id"]))

    async def add_ice_candidates(self, pc_id: str, candidates: Sequence[IceCandidateIn]) -> None:
        handler = self._handlers.get(pc_id)
        if handler is None:
            raise NotFoundError("connection not found")
        await handler.handle_patch_request(
            SmallWebRTCPatchRequest(
                pc_id=pc_id,
                candidates=[
                    IceCandidate(
                        candidate=c.candidate,
                        sdp_mid=c.sdp_mid,
                        sdp_mline_index=c.sdp_mline_index,
                    )
                    for c in candidates
                ],
            )
        )

    async def release(self, pc_id: str) -> None:
        handler = self._handlers.pop(pc_id, None)
        if handler is not None:
            await handler.close()

    async def close(self) -> None:
        handlers = set(self._handlers.values())
        self._handlers.clear()
        for handler in handlers:
            await handler.close()
