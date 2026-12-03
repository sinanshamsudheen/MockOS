"""``IdentityService``: implements ``IdentityFacade`` and the identity API use cases."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import UUID

from mockos.modules.identity.application.errors import GiftCodeExpiredError, GiftCodeRedeemedError
from mockos.modules.identity.application.ports import (
    AuthAdmin,
    ParsedResume,
    PdfTextExtractor,
    ResumeParser,
    ResumeStorage,
    UnitOfWorkFactory,
)
from mockos.modules.identity.application.public import CandidateContext
from mockos.modules.identity.application.views import (
    ConsentView,
    MeView,
    ProfileInput,
    ProfileView,
    ResumeUploadView,
    ResumeView,
)
from mockos.modules.identity.domain.gift import (
    GiftCode,
    GiftCodeStatus,
    extend_access,
    gift_code_expiry,
    gift_code_status,
    new_gift_code,
    normalize_gift_code,
)
from mockos.modules.identity.domain.profile import (
    OnboardingRuleError,
    Profile,
    apply_consent,
    apply_onboarding,
    has_access,
    onboarding_complete,
)
from mockos.modules.identity.domain.resume import (
    Resume,
    ResumeUploadCheck,
    build_resume_summary,
    check_resume_upload,
    resume_storage_path,
    wrap_resume_text,
)
from mockos.shared.clock import utc_now
from mockos.shared.errors import (
    ConflictError,
    InvalidRequestError,
    NotFoundError,
    PayloadTooLargeError,
    ServiceUnavailableError,
)
from mockos.shared.events import AccountDeleted, EventBus
from mockos.shared.tasks import fire_and_forget
from mockos.shared.types import JobStatus, UserId, new_id

logger = logging.getLogger(__name__)


class IdentityService:
    def __init__(
        self,
        *,
        uow_factory: UnitOfWorkFactory,
        storage: ResumeStorage,
        auth_admin: AuthAdmin,
        parser: ResumeParser,
        extractor: PdfTextExtractor,
        bus: EventBus,
        resume_max_bytes: int,
        gift_days: int,
        gift_valid_days: int,
        resume_retention_days: int,
        now: Callable[[], datetime] = utc_now,
    ) -> None:
        self._uow_factory = uow_factory
        self._storage = storage
        self._auth_admin = auth_admin
        self._parser = parser
        self._extractor = extractor
        self._bus = bus
        self._resume_max_bytes = resume_max_bytes
        self._gift_days = gift_days
        self._gift_valid_days = gift_valid_days
        self._resume_retention_days = resume_retention_days
        self._now = now

    @property
    def resume_max_bytes(self) -> int:
        return self._resume_max_bytes

    # --- profile & consent -------------------------------------------------------------

    async def get_me(self, user_id: UserId, email: str | None) -> MeView:
        now = self._now()
        async with self._uow_factory() as uow:
            profile = await uow.profiles.get(user_id)
            if profile is not None:
                await uow.profiles.touch_last_seen(user_id, now)
                await uow.commit()
        return _me_view(user_id, email, profile, now)

    async def update_profile(
        self, user_id: UserId, email: str | None, data: ProfileInput
    ) -> MeView:
        now = self._now()
        async with self._uow_factory() as uow:
            existing = await uow.profiles.get(user_id)
            try:
                profile = apply_onboarding(
                    existing,
                    user_id=user_id,
                    full_name=data.full_name,
                    branch=data.branch,
                    college=data.college,
                    graduation_year=data.graduation_year,
                    target_companies=data.target_companies,
                    placed_company=data.placed_company,
                    adult_confirmed=data.confirm_adult,
                    now=now,
                )
            except OnboardingRuleError as exc:
                raise InvalidRequestError(str(exc)) from exc
            await uow.profiles.save_onboarding(profile)
            await uow.commit()
        return _me_view(user_id, email, profile, now)

    async def update_consent(self, user_id: UserId, corpus_consent: bool) -> ConsentView:
        now = self._now()
        async with self._uow_factory() as uow:
            profile = await uow.profiles.get(user_id)
            if profile is None:
                raise InvalidRequestError("complete onboarding before changing consent")
            updated = apply_consent(profile, corpus_consent=corpus_consent, now=now)
            await uow.profiles.set_consent(
                user_id, updated.corpus_consent, updated.corpus_consent_at
            )
            await uow.commit()
        return ConsentView(
            corpus_consent=updated.corpus_consent, corpus_consent_at=updated.corpus_consent_at
        )

    # --- resume ------------------------------------------------------------------------

    async def upload_resume(self, user_id: UserId, data: bytes) -> ResumeUploadView:
        check = check_resume_upload(data, self._resume_max_bytes)
        if check is ResumeUploadCheck.TOO_LARGE:
            raise PayloadTooLargeError(f"resume exceeds {self._resume_max_bytes} bytes")
        if check is ResumeUploadCheck.NOT_PDF:
            raise InvalidRequestError("resume must be a PDF")

        resume_id = new_id()
        path = resume_storage_path(user_id, resume_id)
        await self._upload_file(path, data)

        now = self._now()
        previous: list[Resume] = []
        async with self._uow_factory() as uow:
            previous = await uow.resumes.list_for_user(user_id)
            await uow.resumes.add(
                Resume(
                    id=resume_id,
                    user_id=user_id,
                    storage_path=path,
                    parsed=None,
                    parse_status=JobStatus.PENDING,
                    created_at=now,
                )
            )
            if previous:
                await uow.resumes.delete_ids([r.id for r in previous])
            await uow.commit()

        if previous:
            try:
                await self._remove_files([r.storage_path for r in previous])
            except ServiceUnavailableError:
                logger.warning("could not remove %d replaced resume file(s)", len(previous))

        fire_and_forget(
            self._parse_resume(resume_id, data), name="identity.parse_resume", bounded=True
        )
        return ResumeUploadView(resume_id=resume_id, parse_status=JobStatus.PENDING)

    async def get_resume(self, user_id: UserId) -> ResumeView:
        async with self._uow_factory() as uow:
            resume = await uow.resumes.latest_for_user(user_id)
        if resume is None:
            raise NotFoundError("no resume uploaded")
        return ResumeView(
            resume_id=resume.id,
            parse_status=resume.parse_status,
            created_at=resume.created_at,
            parsed=_parsed(resume),
        )

    async def delete_resume(self, user_id: UserId) -> None:
        async with self._uow_factory() as uow:
            rows = await uow.resumes.list_for_user(user_id)
        if not rows:
            return
        # Storage first: if it fails the rows stay, so the user can retry.
        await self._remove_files([r.storage_path for r in rows])
        async with self._uow_factory() as uow:
            await uow.resumes.delete_ids([r.id for r in rows])
            await uow.commit()

    async def _parse_resume(self, resume_id: UUID, data: bytes) -> None:
        """Background job. Failures are recorded on the row, never raised."""
        parsed: ParsedResume | None = None
        try:
            text = await self._extractor.extract_text(data)
            if text.strip():
                parsed = await self._parser.parse(wrap_resume_text(text))
        except Exception as exc:
            logger.warning("resume %s parse failed: %s", resume_id, type(exc).__name__)
        status = JobStatus.READY if parsed is not None else JobStatus.FAILED
        payload = parsed.model_dump(mode="json") if parsed is not None else None
        async with self._uow_factory() as uow:
            await uow.resumes.set_parse_result(resume_id, status, payload)
            await uow.commit()

    # --- account -----------------------------------------------------------------------

    async def delete_account(self, user_id: UserId) -> None:
        async with self._uow_factory() as uow:
            rows = await uow.resumes.list_for_user(user_id)
        await self._remove_files([r.storage_path for r in rows])
        try:
            await self._auth_admin.delete_user(user_id)
        except Exception as exc:
            logger.exception("auth user deletion failed")
            raise ServiceUnavailableError("account deletion failed, please retry") from exc
        self._bus.publish(AccountDeleted(user_id=user_id))

    # --- gift codes --------------------------------------------------------------------

    async def redeem_gift_code(self, user_id: UserId, raw_code: str) -> datetime:
        now = self._now()
        code = normalize_gift_code(raw_code)
        async with self._uow_factory() as uow:
            gift = await uow.gift_codes.get_for_update(code)
            if gift is None:
                raise NotFoundError("gift code not found")
            status = gift_code_status(gift, now)
            if status is GiftCodeStatus.REDEEMED:
                raise GiftCodeRedeemedError()
            if status is GiftCodeStatus.EXPIRED:
                raise GiftCodeExpiredError()
            profile = await uow.profiles.get(user_id)
            if profile is None:
                raise ConflictError("complete onboarding before redeeming a gift code")
            access_until = extend_access(profile.access_until, now, gift.days)
            await uow.gift_codes.mark_redeemed(code, user_id, now)
            await uow.profiles.set_access_until(user_id, access_until)
            await uow.commit()
        return access_until

    async def issue_gift_code(self, issuer_id: UserId, contribution_id: UUID) -> str:
        now = self._now()
        gift = GiftCode(
            code=new_gift_code(),
            issuer_id=issuer_id,
            contribution_id=contribution_id,
            days=self._gift_days,
            redeemed_by=None,
            redeemed_at=None,
            expires_at=gift_code_expiry(now, self._gift_valid_days),
        )
        async with self._uow_factory() as uow:
            await uow.gift_codes.add(gift)
            await uow.commit()
        return gift.code

    # --- facade (IdentityFacade / AdminChecker) ------------------------------------------

    async def get_candidate_context(self, user_id: UserId) -> CandidateContext | None:
        now = self._now()
        async with self._uow_factory() as uow:
            profile = await uow.profiles.get(user_id)
            if profile is None or not onboarding_complete(profile):
                return None
            resume = await uow.resumes.latest_for_user(user_id)
        return CandidateContext(
            user_id=user_id,
            first_name=_first_name(profile.full_name),
            branch=profile.branch,
            target_companies=profile.target_companies,
            corpus_consent=profile.corpus_consent,
            placed_company=profile.placed_company,
            has_access=has_access(profile.access_until, now),
            access_until=profile.access_until,
            is_admin=profile.is_admin,
            resume_summary=_resume_summary(resume),
        )

    async def is_admin(self, user_id: UserId) -> bool:
        async with self._uow_factory() as uow:
            profile = await uow.profiles.get(user_id)
        return profile is not None and profile.is_admin

    async def first_name(self, user_id: UserId) -> str | None:
        async with self._uow_factory() as uow:
            profile = await uow.profiles.get(user_id)
        return None if profile is None else _first_name(profile.full_name)

    # --- retention ---------------------------------------------------------------------

    async def purge_stale_resumes(self) -> int:
        """Delete resumes whose owner has not signed in for ``RESUME_RETENTION_DAYS``."""
        cutoff = self._now() - timedelta(days=self._resume_retention_days)
        async with self._uow_factory() as uow:
            stale = await uow.resumes.list_stale(cutoff)
        if not stale:
            return 0
        await self._remove_files([r.storage_path for r in stale])
        async with self._uow_factory() as uow:
            await uow.resumes.delete_ids([r.id for r in stale])
            await uow.commit()
        return len(stale)

    # --- provider boundaries -----------------------------------------------------------

    async def _upload_file(self, path: str, data: bytes) -> None:
        try:
            await self._storage.upload(path, data)
        except Exception as exc:
            logger.exception("resume storage upload failed")
            raise ServiceUnavailableError("resume storage unavailable") from exc

    async def _remove_files(self, paths: list[str]) -> None:
        if not paths:
            return
        try:
            await self._storage.remove(paths)
        except Exception as exc:
            logger.exception("resume storage removal failed")
            raise ServiceUnavailableError("resume storage unavailable") from exc


def _me_view(user_id: UserId, email: str | None, profile: Profile | None, now: datetime) -> MeView:
    access_until = profile.access_until if profile is not None else None
    return MeView(
        user_id=user_id,
        email=email,
        profile=None
        if profile is None
        else ProfileView.model_validate(profile, from_attributes=True),
        onboarding_complete=onboarding_complete(profile),
        has_access=has_access(access_until, now),
        access_until=access_until,
    )


def _parsed(resume: Resume) -> ParsedResume | None:
    if resume.parsed is None:
        return None
    return ParsedResume.model_validate(resume.parsed)


def _resume_summary(resume: Resume | None) -> str | None:
    if resume is None or resume.parsed is None:
        return None
    parsed = ParsedResume.model_validate(resume.parsed)
    return build_resume_summary(
        summary=parsed.summary,
        skills=parsed.skills,
        project_names=[p.name for p in parsed.projects],
        companies=[e.company for e in parsed.experience],
    )


def _first_name(full_name: str) -> str:
    parts = full_name.split()
    return parts[0] if parts else full_name
