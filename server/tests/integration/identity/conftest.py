"""identity integration fixtures: the real service and repositories over Postgres.

Providers are replaced by fakes (storage, parser, auth admin). PDF text extraction is real
(PyMuPDF), so uploaded PDFs built in the test go through the production extractor.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pymupdf
import pytest
from sqlalchemy import text

from mockos.modules.identity.application.ports import (
    ParsedExperience,
    ParsedProject,
    ParsedResume,
)
from mockos.modules.identity.application.public import IdentityFacade
from mockos.modules.identity.application.services import IdentityService
from mockos.modules.identity.persistence.repositories import SqlAlchemyIdentityUnitOfWork
from mockos.modules.identity.providers.pymupdf_text import PyMuPdfTextExtractor
from mockos.shared.auth import AdminChecker
from mockos.shared.config import Settings
from mockos.shared.db import SessionFactory
from mockos.shared.di import ServiceRegistry
from mockos.shared.events import EventBus
from mockos.shared.types import UserId


class RecordingStorage:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    async def upload(self, path: str, data: bytes) -> None:
        self.files[path] = data

    async def remove(self, paths: list[str]) -> None:
        for p in paths:
            self.files.pop(p, None)


class DbAuthAdmin:
    """Stands in for ``auth.admin.delete_user``: deletes the auth row, so cascades really run."""

    def __init__(self, session_factory: SessionFactory) -> None:
        self._factory = session_factory

    async def delete_user(self, user_id: UserId) -> None:
        async with self._factory() as s:
            await s.execute(text("DELETE FROM auth.users WHERE id = :id"), {"id": user_id})
            await s.commit()


class StubParser:
    def __init__(self) -> None:
        self.texts: list[str] = []
        self.fail = False

    async def parse(self, resume_text: str) -> ParsedResume:
        self.texts.append(resume_text)
        if self.fail:
            raise RuntimeError("llm unavailable")
        return ParsedResume(
            summary="Backend engineer",
            skills=["Python", "SQL"],
            projects=[ParsedProject(name="Ledger", tech_stack=["Go"])],
            experience=[ParsedExperience(company="Acme", role="SWE")],
        )


@dataclass
class IdentityHarness:
    session_factory: SessionFactory
    storage: RecordingStorage = field(default_factory=RecordingStorage)
    parser: StubParser = field(default_factory=StubParser)
    service: IdentityService | None = None

    def register(self, registry: ServiceRegistry, bus: EventBus) -> None:
        assert self.service is not None
        registry.register(IdentityService, self.service)
        registry.register(IdentityFacade, self.service)  # type: ignore[type-abstract]
        registry.register(AdminChecker, self.service)  # type: ignore[type-abstract]


@pytest.fixture
def identity(clean_db: SessionFactory, settings: Settings) -> IdentityHarness:
    h = IdentityHarness(session_factory=clean_db)
    h.service = IdentityService(
        uow_factory=lambda: SqlAlchemyIdentityUnitOfWork(clean_db),
        storage=h.storage,
        auth_admin=DbAuthAdmin(clean_db),
        parser=h.parser,
        extractor=PyMuPdfTextExtractor(),
        bus=EventBus(),
        resume_max_bytes=settings.RESUME_MAX_BYTES,
        gift_days=settings.GIFT_CODE_DAYS,
        gift_valid_days=settings.GIFT_CODE_VALID_DAYS,
        resume_retention_days=settings.RESUME_RETENTION_DAYS,
    )
    return h


@pytest.fixture
def pdf_factory() -> Callable[[str], bytes]:
    """``pdf_factory("Python")`` -> a real one-page PDF whose text is the argument."""

    def _make(body: str) -> bytes:
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((72, 72), body)
        data = doc.tobytes()
        doc.close()
        return data

    return _make


@pytest.fixture
def profile_body() -> dict[str, Any]:
    return {
        "full_name": "Asha Rao",
        "branch": "cs",
        "college": "Example College",
        "graduation_year": 2027,
        "target_companies": ["acme"],
        "placed_company": None,
        "confirm_adult": True,
    }
