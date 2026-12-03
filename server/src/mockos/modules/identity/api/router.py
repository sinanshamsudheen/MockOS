"""identity routes: profile, onboarding, consent, resume, account deletion, gift codes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, UploadFile, status

from mockos.modules.identity.api.schemas import (
    ConsentResponse,
    ConsentUpdateRequest,
    DeleteAccountRequest,
    GiftRedeemRequest,
    GiftRedeemResponse,
    MeResponse,
    ProfileUpdateRequest,
    ResumeResponse,
    ResumeUploadResponse,
)
from mockos.shared.auth import CurrentUser
from mockos.shared.errors import NotImplementedYetError, problem_responses

router = APIRouter(tags=["identity"], responses=problem_responses(401, 422, 501))


@router.get("/me")
async def identity_get_me(user: CurrentUser) -> MeResponse:
    """Profile + onboarding status + access window."""
    raise NotImplementedYetError


@router.put("/me/profile")
async def identity_update_profile(user: CurrentUser, body: ProfileUpdateRequest) -> MeResponse:
    """Create/update profile (onboarding, FR-ACC-2)."""
    raise NotImplementedYetError


@router.put("/me/consent")
async def identity_update_consent(user: CurrentUser, body: ConsentUpdateRequest) -> ConsentResponse:
    """Separate, revocable corpus consent (FR-ACC-3)."""
    raise NotImplementedYetError


@router.post(
    "/me/resume",
    status_code=status.HTTP_202_ACCEPTED,
    responses=problem_responses(413),
)
async def identity_upload_resume(
    user: CurrentUser, file: Annotated[UploadFile, File(description="PDF, <= 2 MB")]
) -> ResumeUploadResponse:
    """Upload a PDF resume; parsing runs in the background (FR-ACC-4)."""
    raise NotImplementedYetError


@router.get("/me/resume", responses=problem_responses(404))
async def identity_get_resume(user: CurrentUser) -> ResumeResponse:
    """Latest parsed resume."""
    raise NotImplementedYetError


@router.delete("/me/resume", status_code=status.HTTP_204_NO_CONTENT)
async def identity_delete_resume(user: CurrentUser) -> None:
    """Delete resume file + parsed data."""
    raise NotImplementedYetError


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def identity_delete_account(user: CurrentUser, body: DeleteAccountRequest) -> None:
    """Delete account and all data (FR-ACC-5)."""
    raise NotImplementedYetError


@router.post("/gift-codes/redeem", responses=problem_responses(404, 409))
async def identity_redeem_gift_code(
    user: CurrentUser, body: GiftRedeemRequest
) -> GiftRedeemResponse:
    """Redeem a gift code; extends ``access_until``."""
    raise NotImplementedYetError
