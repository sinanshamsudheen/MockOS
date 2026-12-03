"""FR-CODE-2, FR-CODE-3: code_exec repositories against real Postgres (DATABASE.md §3.4)."""

from collections.abc import Awaitable, Callable
from uuid import UUID

from mockos.modules.code_exec.domain.models import (
    CaseResult,
    CaseVerdict,
    CodeCase,
    EvaluationReport,
    SubmissionRecord,
)
from mockos.modules.code_exec.domain.seeds import build_problem_seed
from mockos.modules.code_exec.persistence.repositories import (
    SqlProblemRepository,
    SqlSubmissionRepository,
)
from mockos.shared.db import SessionFactory
from mockos.shared.types import (
    Language,
    SessionId,
    SubmissionKind,
    SubmissionStatus,
    UserId,
    new_id,
)

from .conftest import insert_session

STARTERS = {lang.value: "// starter" for lang in Language}


def _seed(slug: str = "two-sum-count", title: str = "Two Sum Count"):  # type: ignore[no-untyped-def]
    tests = [
        CodeCase(name="sample_a", stdin="1", expected="1", hidden=False),
        CodeCase(name="hidden_a", stdin="2", expected="SECRET", hidden=True),
        CodeCase(name="n1e2", stdin="3", expected="3", hidden=True, size_class=2),
    ]
    return build_problem_seed(
        meta={"slug": slug, "title": title, "difficulty": "easy", "tags": ["arrays"]},
        statement_md="# Statement",
        starter_files=STARTERS,
        tests=tests,
    )


async def test_upsert_keeps_problem_id_and_replaces_tests(clean_db: SessionFactory) -> None:
    """FR-CODE-2: upserting by slug keeps the id stable (submissions reference it)."""
    repo = SqlProblemRepository(clean_db)
    first = await repo.upsert_problem(_seed())
    second = await repo.upsert_problem(_seed(title="Renamed"))
    assert first == second
    meta = await repo.get_problem(first)
    assert meta is not None
    assert meta.title == "Renamed"
    cases = await repo.list_cases(first)
    assert sorted(c.name for c in cases) == ["hidden_a", "n1e2", "sample_a"]
    scale = next(c for c in cases if c.name == "n1e2")
    assert scale.size_class == 2
    assert scale.hidden is True


async def test_assign_if_absent_is_idempotent(
    clean_db: SessionFactory, make_user: Callable[[], Awaitable[UserId]]
) -> None:
    """FR-CODE-1: one problem per session; a second assignment does not replace the first."""
    repo = SqlProblemRepository(clean_db)
    problem_id = await repo.upsert_problem(_seed())
    other_id = await repo.upsert_problem(_seed(slug="other-problem", title="Other"))
    user = await make_user()
    session_id = SessionId(await insert_session(clean_db, user))
    assert await repo.assign_if_absent(session_id, problem_id) is True
    assert await repo.assign_if_absent(session_id, other_id) is False
    assert await repo.get_assigned(session_id) == problem_id


async def test_submission_round_trip_keeps_report(
    clean_db: SessionFactory, make_user: Callable[[], Awaitable[UserId]]
) -> None:
    user = await make_user()
    session_id = await insert_session(clean_db, user)
    problem_id = await SqlProblemRepository(clean_db).upsert_problem(_seed())
    repo = SqlSubmissionRepository(clean_db)
    submission_id: UUID = new_id()
    record = SubmissionRecord(
        submission_id=submission_id,
        session_id=SessionId(session_id),
        problem_id=problem_id,
        kind=SubmissionKind.SUBMIT,
        language=Language.PYTHON,
        source="print(1)",
        status=SubmissionStatus.QUEUED,
        t_ms=7,
    )
    await repo.insert(record)
    assert (await repo.get(submission_id)) is not None
    report = EvaluationReport(
        kind=SubmissionKind.SUBMIT,
        status=SubmissionStatus.OK,
        passed=0,
        total=1,
        failing=("hidden_a",),
        tests=(
            CaseResult(name="hidden_a", hidden=True, verdict=CaseVerdict.WRONG_ANSWER, time_ms=3),
        ),
    )
    await repo.save_result(
        record.model_copy(update={"status": SubmissionStatus.OK, "report": report})
    )
    stored = await repo.get(submission_id)
    assert stored is not None
    assert stored.report is not None
    assert stored.status is SubmissionStatus.OK
    assert stored.report.failing == ("hidden_a",)
    assert [s.submission_id for s in await repo.list_for_session(SessionId(session_id))] == [
        submission_id
    ]
