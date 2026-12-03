"""voice HTTP schemas: SmallWebRTC signaling (mirrors Pipecat 1.17's
``SmallWebRTCRequest`` / ``SmallWebRTCPatchRequest`` field names)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class _Schema(BaseModel):
    model_config = ConfigDict(frozen=True)


class WebRtcOffer(_Schema):
    sdp: str = Field(max_length=100_000)
    type: Literal["offer"]
    pc_id: str | None = None
    restart_pc: bool | None = None
    request_data: dict[str, Any] | None = None


class WebRtcAnswer(_Schema):
    sdp: str
    type: Literal["answer"]
    pc_id: str


class IceCandidate(_Schema):
    candidate: str
    sdp_mid: str
    sdp_mline_index: int


class WebRtcIceCandidates(_Schema):
    pc_id: str
    candidates: list[IceCandidate] = Field(max_length=64)
