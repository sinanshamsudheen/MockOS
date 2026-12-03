"""identity SQLAlchemy repositories and unit of work on Postgres (DATABASE.md §3.1, §6).

FR-ACC-2/3/4/5 persistence, plus the atomicity rules the services rely on.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text

from mockos.modules.identity.domain.gift import GiftCode
from mockos.modules.identity.domain.profile import Profile
from mockos.modules.identity.domain.resume import Resume
from mockos.modules.identity.persistence.repositories import SqlAlchemyIdentityUnitOfWork
from mockos.shared.db import SessionFactory
from mockos.shared.types import Branch, JobStatus, UserId, new_id

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


def _profile(user: UserId, **overrides: Any) -> Profile:
    base: dict[str, Any] = {
        "user_id": user,
        "full_name": "Asha Rao",
        "branch": Branch.CS,
        "college": "Example College",
        "graduation_year": 2027,
        "target_companies": ["acme", "globex"],
        "placed_company": None,
        "adult_confirmed_at": NOW,
    }
    base.update(overrides)
    return Profile.model_validate(base)


async def _raw(factory: SessionFactory, sql: str, **params: object) -> Any:
    async with factory() as s:
        return (await s.execute(text(sql), params)).scalar_one()


async def test_fr_acc_2_profile_round_trip_and_arrays(clean_db: SessionFactory, make_user) -> None:
    """FR-ACC-2: onboarding fields persist, including the target_companies array."""
    user = await make_user()
    async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
        await uow.profiles.save_onboarding(_profile(user))
        await uow.commit()
    async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
        loaded = await uow.profiles.get(user)
    assert loaded is not None
    assert loaded.target_companies == ["acme", "globex"]
    assert loaded.branch is Branch.CS
    assert loaded.adult_confirmed_at == NOW


async def test_fr_acc_2_onboarding_upsert_leaves_admin_consent_and_access_alone(
    clean_db: SessionFactory, make_user
) -> None:
    """Onboarding edits must not overwrite admin, consent or access columns."""
    user = await make_user()
    async with clean_db() as s:
        await s.execute(
            text(
                "INSERT INTO app.profiles (user_id, full_name, branch, is_admin, corpus_consent, "
                "access_until) VALUES (:u, 'Old', 'cs', true, true, now() + interval '5 days')"
            ),
            {"u": user},
        )
        await s.commit()
    async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
        await uow.profiles.save_onboarding(_profile(user, full_name="New Name", branch=Branch.ECE))
        await uow.commit()
    async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
        loaded = await uow.profiles.get(user)
    assert loaded is not None
    assert loaded.full_name == "New Name"
    assert loaded.branch is Branch.ECE
    assert loaded.is_admin is True
    assert loaded.corpus_consent is True
    assert loaded.access_until is not None


async def test_fr_acc_3_set_consent_and_last_seen(clean_db: SessionFactory, make_user) -> None:
    user = await make_user()
    async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
        await uow.profiles.save_onboarding(_profile(user))
        await uow.profiles.set_consent(user, True, NOW)
        await uow.profiles.touch_last_seen(user, NOW + timedelta(days=1))
        await uow.commit()
    async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
        loaded = await uow.profiles.get(user)
    assert loaded is not None
    assert loaded.corpus_consent is True
    assert loaded.corpus_consent_at == NOW
    assert loaded.last_seen_at == NOW + timedelta(days=1)


async def test_fr_acc_4_resume_add_latest_and_parse_result(
    clean_db: SessionFactory, make_user
) -> None:
    user = await make_user()
    older = Resume(
        id=new_id(),
        user_id=user,
        storage_path=f"{user}/a.pdf",
        parsed=None,
        parse_status=JobStatus.READY,
        created_at=NOW - timedelta(hours=1),
    )
    newer = older.model_copy(
        update={"id": new_id(), "storage_path": f"{user}/b.pdf", "created_at": NOW}
    )
    async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
        await uow.resumes.add(older)
        await uow.resumes.add(newer)
        await uow.commit()
    async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
        latest = await uow.resumes.latest_for_user(user)
    assert latest is not None
    assert latest.id == newer.id

    async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
        await uow.resumes.set_parse_result(newer.id, JobStatus.READY, {"skills": ["Go"]})
        await uow.commit()
    async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
        after = await uow.resumes.latest_for_user(user)
    assert after is not None
    assert after.parse_status is JobStatus.READY
    assert after.parsed == {"skills": ["Go"]}


async def test_fr_acc_4_set_parse_result_on_missing_row_is_a_noop(
    clean_db: SessionFactory,
) -> None:
    """A parse that finishes after a replace/delete must not resurrect or fail."""
    async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
        await uow.resumes.set_parse_result(new_id(), JobStatus.FAILED, None)
        await uow.commit()


async def test_fr_acc_5_list_stale_uses_last_seen_and_never_matches_null(
    clean_db: SessionFactory, make_user
) -> None:
    """Retention: only users seen before the cutoff; NULL last_seen_at is not stale."""
    stale, fresh, never = await make_user(), await make_user(), await make_user()
    for user, seen in ((stale, NOW - timedelta(days=200)), (fresh, NOW), (never, None)):
        async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
            await uow.profiles.save_onboarding(_profile(user))
            if seen is not None:
                await uow.profiles.touch_last_seen(user, seen)
            await uow.resumes.add(
                Resume(
                    id=new_id(),
                    user_id=user,
                    storage_path=f"{user}/x.pdf",
                    parsed=None,
                    parse_status=JobStatus.PENDING,
                    created_at=NOW,
                )
            )
            await uow.commit()
    async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
        stale_rows = await uow.resumes.list_stale(NOW - timedelta(days=180))
    assert [r.user_id for r in stale_rows] == [stale]


async def test_fr_acc_5_delete_ids_and_cascade_on_auth_delete(
    clean_db: SessionFactory, make_user
) -> None:
    """Deleting the auth user cascades profile, resume and issued gift-code rows (DATABASE §6)."""
    user = await make_user()
    async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
        await uow.profiles.save_onboarding(_profile(user))
        await uow.resumes.add(
            Resume(
                id=new_id(),
                user_id=user,
                storage_path=f"{user}/x.pdf",
                parsed=None,
                parse_status=JobStatus.PENDING,
                created_at=NOW,
            )
        )
        await uow.gift_codes.add(
            GiftCode(
                code="ABCDEFGHJK",
                issuer_id=user,
                contribution_id=None,
                days=14,
                redeemed_by=None,
                redeemed_at=None,
                expires_at=NOW + timedelta(days=90),
            )
        )
        await uow.commit()
    async with clean_db() as s:
        await s.execute(text("DELETE FROM auth.users WHERE id = :u"), {"u": user})
        await s.commit()
    assert await _raw(clean_db, "SELECT count(*) FROM app.profiles") == 0
    assert await _raw(clean_db, "SELECT count(*) FROM app.resumes") == 0
    assert await _raw(clean_db, "SELECT count(*) FROM app.gift_codes") == 0


async def test_fr_corp_4_gift_code_claim_and_lock_read(clean_db: SessionFactory, make_user) -> None:
    issuer = await make_user()
    code = GiftCode(
        code="ZXCVBNMASD",
        issuer_id=issuer,
        contribution_id=None,
        days=14,
        redeemed_by=None,
        redeemed_at=None,
        expires_at=NOW + timedelta(days=90),
    )
    async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
        await uow.gift_codes.add(code)
        await uow.commit()
    redeemer = await make_user()
    async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
        locked = await uow.gift_codes.get_for_update("ZXCVBNMASD")
        await uow.gift_codes.mark_redeemed("ZXCVBNMASD", redeemer, NOW)
        await uow.commit()
    assert locked is not None
    assert locked.redeemed_at is None
    async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
        after = await uow.gift_codes.get_for_update("ZXCVBNMASD")
    assert after is not None
    assert after.redeemed_by == redeemer
    assert after.redeemed_at == NOW


async def test_unit_of_work_without_commit_rolls_back(clean_db: SessionFactory, make_user) -> None:
    """Atomicity: leaving the unit of work without commit() persists nothing."""
    user = await make_user()
    async with SqlAlchemyIdentityUnitOfWork(clean_db) as uow:
        await uow.profiles.save_onboarding(_profile(user))
    assert await _raw(clean_db, "SELECT count(*) FROM app.profiles") == 0
