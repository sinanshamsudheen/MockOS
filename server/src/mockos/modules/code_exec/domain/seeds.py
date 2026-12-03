"""Problem seed validation (CODE_EXECUTION.md §2). Pure: the loader does the file I/O."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from mockos.modules.code_exec.domain.errors import SeedValidationError
from mockos.modules.code_exec.domain.models import Checker, CodeCase, _Frozen
from mockos.shared.types import Difficulty, Language

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
TEST_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
MAX_IO_BYTES = 1024 * 1024


class _SeedMeta(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    slug: str
    title: str = Field(min_length=1, max_length=200)
    difficulty: Difficulty
    tags: list[str] = Field(default_factory=list)
    company_slugs: list[str] = Field(default_factory=list)
    expected_complexity: str | None = None
    checker: Checker = Checker.EXACT
    time_limit_ms: int = Field(default=2000, ge=100, le=30_000)
    memory_limit_mb: int = Field(default=256, ge=16, le=1024)


class ProblemSeed(_Frozen):
    slug: str
    title: str
    statement_md: str
    difficulty: Difficulty
    tags: tuple[str, ...]
    company_slugs: tuple[str, ...]
    expected_complexity: str | None
    checker: Checker
    time_limit_ms: int
    memory_limit_mb: int
    starter_code: dict[str, str]
    tests: tuple[CodeCase, ...]


def _fail(message: str) -> SeedValidationError:
    return SeedValidationError(message)


def build_problem_seed(
    *,
    meta: Mapping[str, object],
    statement_md: str,
    starter_files: Mapping[str, str],
    tests: Sequence[CodeCase],
) -> ProblemSeed:
    """Validate raw seed parts and return an immutable ``ProblemSeed``."""
    try:
        parsed = _SeedMeta.model_validate(dict(meta))
    except ValidationError as exc:
        raise _fail(f"problem.yaml: {exc.errors()[0]['msg']}") from exc

    if not SLUG_RE.match(parsed.slug):
        raise _fail(f"invalid slug {parsed.slug!r}")
    for value in (*parsed.tags, *parsed.company_slugs):
        if not SLUG_RE.match(value):
            raise _fail(f"invalid tag or company slug {value!r}")
    if not statement_md.strip():
        raise _fail("statement.md is empty")

    expected_langs = {lang.value for lang in Language}
    if set(starter_files) != expected_langs:
        missing = sorted(expected_langs - set(starter_files))
        extra = sorted(set(starter_files) - expected_langs)
        raise _fail(f"starter files must cover every language (missing={missing}, extra={extra})")

    _validate_tests(tests)

    return ProblemSeed(
        slug=parsed.slug,
        title=parsed.title,
        statement_md=statement_md,
        difficulty=parsed.difficulty,
        tags=tuple(parsed.tags),
        company_slugs=tuple(parsed.company_slugs),
        expected_complexity=parsed.expected_complexity,
        checker=parsed.checker,
        time_limit_ms=parsed.time_limit_ms,
        memory_limit_mb=parsed.memory_limit_mb,
        starter_code=dict(starter_files),
        tests=tuple(tests),
    )


def _validate_tests(tests: Sequence[CodeCase]) -> None:
    names = [t.name for t in tests]
    if len(set(names)) != len(names):
        raise _fail("test names must be unique within a problem")
    for test in tests:
        if not TEST_NAME_RE.match(test.name):
            raise _fail(f"invalid test name {test.name!r}")
        if len(test.stdin.encode()) > MAX_IO_BYTES or len(test.expected.encode()) > MAX_IO_BYTES:
            raise _fail(f"test {test.name!r} exceeds {MAX_IO_BYTES} bytes")
        if test.size_class is not None:
            if not test.hidden:
                raise _fail(f"scale test {test.name!r} must be hidden")
            if test.size_class < 0:
                raise _fail(f"scale test {test.name!r} has negative size class")
    visible = [t for t in tests if not t.hidden and t.size_class is None]
    hidden = [t for t in tests if t.hidden and t.size_class is None]
    if not visible:
        raise _fail("at least one visible test is required")
    if not hidden:
        raise _fail("at least one hidden test is required")
