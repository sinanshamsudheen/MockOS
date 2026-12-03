"""identity routes: profile, onboarding, consent, resume, account deletion, gift codes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile, status

from mockos.modules.identity.api.schemas import (
    AccessWindow,
    CandidateProfile,
    ConsentResponse,
    ConsentUpdateRequest,
    DeleteAccountRequest,
    GiftRedeemRequest,
    GiftRedeemResponse,
    MeResponse,
    Profile,
    ProfileUpdateRequest,
    ResumeResponse,
    ResumeUploadResponse,
)
from mockos.modules.identity.application.services import IdentityService
from mockos.modules.identity.application.views import MeView, ProfileInput
from mockos.shared.auth import CurrentUser
from mockos.shared.di import service
from mockos.shared.errors import problem_responses

router = APIRouter(tags=["identity"], responses=problem_responses(401, 422, 501))

Identity = Annotated[IdentityService, Depends(service(IdentityService))]


def _me(view: MeView) -> MeResponse:
    return MeResponse(
        user_id=view.user_id,
        email=view.email,
        profile=None
        if view.profile is None
        else Profile.model_validate(view.profile, from_attributes=True),
        onboarding_complete=view.onboarding_complete,
        access=AccessWindow(has_access=view.has_access, access_until=view.access_until),
    )


@router.get("/me")
async def identity_get_me(user: CurrentUser, svc: Identity) -> MeResponse:
    """Profile + onboarding status + access window."""
    return _me(await svc.get_me(user.user_id, user.email))


@router.put("/me/profile")
async def identity_update_profile(
    user: CurrentUser, body: ProfileUpdateRequest, svc: Identity
) -> MeResponse:
    """Create/update profile (onboarding, FR-ACC-2)."""
    view = await svc.update_profile(
        user.user_id, user.email, ProfileInput.model_validate(body, from_attributes=True)
    )
    return _me(view)


@router.put("/me/consent")
async def identity_update_consent(
    user: CurrentUser, body: ConsentUpdateRequest, svc: Identity
) -> ConsentResponse:
    """Separate, revocable corpus consent (FR-ACC-3)."""
    view = await svc.update_consent(user.user_id, body.corpus_consent)
    return ConsentResponse(
        corpus_consent=view.corpus_consent, corpus_consent_at=view.corpus_consent_at
    )


@router.post(
    "/me/resume",
    status_code=status.HTTP_202_ACCEPTED,
    responses=problem_responses(413),
)
async def identity_upload_resume(
    user: CurrentUser,
    file: Annotated[UploadFile, File(description="PDF, <= 2 MB")],
    svc: Identity,
) -> ResumeUploadResponse:
    """Upload a PDF resume; parsing runs in the background (FR-ACC-4)."""
    # Read at most one byte past the limit so oversize uploads are detected without buffering them.
    data = await file.read(svc.resume_max_bytes + 1)
    view = await svc.upload_resume(user.user_id, data)
    return ResumeUploadResponse(resume_id=view.resume_id, parse_status=view.parse_status)


@router.get("/me/resume", responses=problem_responses(404))
async def identity_get_resume(user: CurrentUser, svc: Identity) -> ResumeResponse:
    """Latest parsed resume."""
    view = await svc.get_resume(user.user_id)
    return ResumeResponse(
        resume_id=view.resume_id,
        parse_status=view.parse_status,
        created_at=view.created_at,
        parsed=None
        if view.parsed is None
        else CandidateProfile.model_validate(view.parsed, from_attributes=True),
    )


@router.delete("/me/resume", status_code=status.HTTP_204_NO_CONTENT)
async def identity_delete_resume(user: CurrentUser, svc: Identity) -> None:
    """Delete resume file + parsed data."""
    await svc.delete_resume(user.user_id)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def identity_delete_account(
    user: CurrentUser, body: DeleteAccountRequest, svc: Identity
) -> None:
    """Delete account and all data (FR-ACC-5)."""
    await svc.delete_account(user.user_id)


@router.post("/gift-codes/redeem", responses=problem_responses(404, 409))
async def identity_redeem_gift_code(
    user: CurrentUser, body: GiftRedeemRequest, svc: Identity
) -> GiftRedeemResponse:
    """Redeem a gift code; extends ``access_until``."""
    access_until = await svc.redeem_gift_code(user.user_id, body.code)
    return GiftRedeemResponse(access_until=access_until)
