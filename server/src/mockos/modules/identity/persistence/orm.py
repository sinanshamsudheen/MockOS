"""identity tables (schema ``app``). See docs/DATABASE.md §3.1."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, SmallInteger, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from mockos.shared.db import APP_SCHEMA, Base, pg_enum
from mockos.shared.types import Branch, JobStatus

TZ = TIMESTAMP(timezone=True)


class ProfileRow(Base):
    __tablename__ = "profiles"
    __table_args__ = ({"schema": APP_SCHEMA},)

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("auth.users.id", ondelete="CASCADE"), primary_key=True
    )
    full_name: Mapped[str] = mapped_column(Text)
    branch: Mapped[Branch] = mapped_column(pg_enum(Branch, "branch"))
    college: Mapped[str | None] = mapped_column(Text)
    graduation_year: Mapped[int | None] = mapped_column(SmallInteger)
    target_companies: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default="{}", default=list
    )
    is_admin: Mapped[bool] = mapped_column(Boolean, server_default="false", default=False)
    corpus_consent: Mapped[bool] = mapped_column(Boolean, server_default="false", default=False)
    corpus_consent_at: Mapped[datetime | None] = mapped_column(TZ)
    placed_company: Mapped[str | None] = mapped_column(Text)
    access_until: Mapped[datetime | None] = mapped_column(TZ)
    adult_confirmed_at: Mapped[datetime | None] = mapped_column(TZ)
    last_seen_at: Mapped[datetime | None] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now(), onupdate=func.now())


class ResumeRow(Base):
    __tablename__ = "resumes"
    __table_args__ = ({"schema": APP_SCHEMA},)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("auth.users.id", ondelete="CASCADE"), index=True
    )
    storage_path: Mapped[str] = mapped_column(Text)
    parsed: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    parse_status: Mapped[JobStatus] = mapped_column(
        pg_enum(JobStatus, "job_status"), server_default="pending", default=JobStatus.PENDING
    )
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class GiftCodeRow(Base):
    __tablename__ = "gift_codes"
    __table_args__ = ({"schema": APP_SCHEMA},)

    code: Mapped[str] = mapped_column(Text, primary_key=True)
    issuer_id: Mapped[UUID] = mapped_column(ForeignKey("auth.users.id", ondelete="CASCADE"))
    contribution_id: Mapped[UUID | None] = mapped_column()  # corpus.contributions.id, no FK by rule
    days: Mapped[int] = mapped_column(SmallInteger, server_default="14", default=14)
    redeemed_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("auth.users.id", ondelete="SET NULL")
    )
    redeemed_at: Mapped[datetime | None] = mapped_column(TZ)
    expires_at: Mapped[datetime] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
