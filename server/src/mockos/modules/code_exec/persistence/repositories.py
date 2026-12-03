"""SQLAlchemy repositories for code_exec (DATABASE.md §3.4). Each method opens its own
session and returns domain models, never ORM rows."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from mockos.modules.code_exec.domain.models import (
    Checker,
    CodeCase,
    EvaluationReport,
    ProblemMeta,
    SubmissionRecord,
)
from mockos.modules.code_exec.domain.seeds import ProblemSeed
from mockos.modules.code_exec.persistence.orm import (
    CodeSubmissionRow,
    CodingProblemRow,
    CodingTestCaseRow,
    SessionProblemRow,
)
from mockos.shared.db import SessionFactory
from mockos.shared.types import (
    Difficulty,
    Language,
    SessionId,
    SubmissionKind,
    SubmissionStatus,
    new_id,
)


def _problem_meta(row: CodingProblemRow) -> ProblemMeta:
    return ProblemMeta(
        problem_id=row.id,
        slug=row.slug,
        title=row.title,
        statement_md=row.statement_md,
        difficulty=Difficulty(row.difficulty),
        tags=tuple(row.tags),
        company_slugs=tuple(row.company_slugs),
        starter_code=dict(row.starter_code),
        time_limit_ms=row.time_limit_ms,
        memory_limit_mb=row.memory_limit_mb,
        expected_complexity=row.expected_complexity,
        checker=Checker(row.checker),
    )


def _case(row: CodingTestCaseRow) -> CodeCase:
    return CodeCase(
        name=row.name,
        stdin=row.stdin,
        expected=row.expected,
        hidden=row.is_hidden,
        size_class=row.size_class,
    )


class SqlProblemRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._sf = session_factory

    async def list_catalog(self) -> list[ProblemMeta]:
        async with self._sf() as s:
            rows = (
                await s.execute(select(CodingProblemRow).order_by(CodingProblemRow.slug))
            ).scalars()
            return [_problem_meta(r) for r in rows]

    async def get_problem(self, problem_id: UUID) -> ProblemMeta | None:
        async with self._sf() as s:
            row = await s.get(CodingProblemRow, problem_id)
            return _problem_meta(row) if row is not None else None

    async def list_cases(self, problem_id: UUID) -> list[CodeCase]:
        async with self._sf() as s:
            stmt = (
                select(CodingTestCaseRow)
                .where(CodingTestCaseRow.problem_id == problem_id)
                .order_by(CodingTestCaseRow.name)
            )
            return [_case(r) for r in (await s.execute(stmt)).scalars()]

    async def get_assigned(self, session_id: SessionId) -> UUID | None:
        async with self._sf() as s:
            stmt = select(SessionProblemRow.problem_id).where(
                SessionProblemRow.session_id == session_id
            )
            return (await s.execute(stmt)).scalar_one_or_none()

    async def assign_if_absent(self, session_id: SessionId, problem_id: UUID) -> bool:
        async with self._sf() as s:
            stmt = (
                pg_insert(SessionProblemRow)
                .values(session_id=session_id, problem_id=problem_id)
                .on_conflict_do_nothing(index_elements=[SessionProblemRow.session_id])
                .returning(SessionProblemRow.session_id)
            )
            inserted = (await s.execute(stmt)).scalar_one_or_none()
            await s.commit()
            return inserted is not None

    async def upsert_problem(self, seed: ProblemSeed) -> UUID:
        values = {
            "title": seed.title,
            "statement_md": seed.statement_md,
            "difficulty": seed.difficulty,
            "tags": list(seed.tags),
            "company_slugs": list(seed.company_slugs),
            "starter_code": dict(seed.starter_code),
            "time_limit_ms": seed.time_limit_ms,
            "memory_limit_mb": seed.memory_limit_mb,
            "expected_complexity": seed.expected_complexity,
            "checker": seed.checker.value,
        }
        async with self._sf() as s:
            stmt = (
                pg_insert(CodingProblemRow)
                .values(id=new_id(), slug=seed.slug, **values)
                .on_conflict_do_update(
                    index_elements=[CodingProblemRow.slug],
                    set_=values,
                )
                .returning(CodingProblemRow.id)
            )
            problem_id = (await s.execute(stmt)).scalar_one()
            await s.execute(
                delete(CodingTestCaseRow).where(CodingTestCaseRow.problem_id == problem_id)
            )
            s.add_all(
                CodingTestCaseRow(
                    id=new_id(),
                    problem_id=problem_id,
                    name=t.name,
                    stdin=t.stdin,
                    expected=t.expected,
                    is_hidden=t.hidden,
                    size_class=t.size_class,
                )
                for t in seed.tests
            )
            await s.commit()
            return problem_id


def _record(row: CodeSubmissionRow) -> SubmissionRecord:
    report = EvaluationReport.model_validate(row.result) if row.result is not None else None
    return SubmissionRecord(
        submission_id=row.id,
        session_id=SessionId(row.session_id),
        problem_id=row.problem_id,
        kind=SubmissionKind(row.kind),
        language=Language(row.language),
        source=row.source,
        status=SubmissionStatus(row.status),
        t_ms=row.t_ms,
        report=report,
    )


class SqlSubmissionRepository:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._sf = session_factory

    async def insert(self, record: SubmissionRecord) -> None:
        async with self._sf() as s:
            s.add(
                CodeSubmissionRow(
                    id=record.submission_id,
                    session_id=record.session_id,
                    problem_id=record.problem_id,
                    kind=record.kind,
                    status=record.status,
                    language=record.language.value,
                    source=record.source,
                    result=None,
                    passed=None,
                    total=None,
                    t_ms=record.t_ms,
                )
            )
            await s.commit()

    async def save_result(self, record: SubmissionRecord) -> None:
        report = record.report
        async with self._sf() as s:
            await s.execute(
                update(CodeSubmissionRow)
                .where(CodeSubmissionRow.id == record.submission_id)
                .values(
                    status=record.status,
                    result=report.model_dump(mode="json") if report is not None else None,
                    passed=report.passed if report is not None else None,
                    total=report.total if report is not None else None,
                )
            )
            await s.commit()

    async def get(self, submission_id: UUID) -> SubmissionRecord | None:
        async with self._sf() as s:
            row = await s.get(CodeSubmissionRow, submission_id)
            return _record(row) if row is not None else None

    async def list_for_session(self, session_id: SessionId) -> list[SubmissionRecord]:
        async with self._sf() as s:
            stmt = (
                select(CodeSubmissionRow)
                .where(CodeSubmissionRow.session_id == session_id)
                .order_by(CodeSubmissionRow.created_at, CodeSubmissionRow.id)
            )
            return [_record(r) for r in (await s.execute(stmt)).scalars()]
