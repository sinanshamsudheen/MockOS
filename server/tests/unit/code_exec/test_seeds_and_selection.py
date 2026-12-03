"""FR-CODE-2, FR-CODE-3: problem seed validation and problem selection."""

from uuid import UUID

import pytest

from mockos.modules.code_exec.domain.errors import SeedValidationError
from mockos.modules.code_exec.domain.models import Checker, CodeCase, ProblemMeta
from mockos.modules.code_exec.domain.seeds import ProblemSeed, build_problem_seed
from mockos.modules.code_exec.domain.selection import select_problem
from mockos.shared.types import Difficulty, Language

LANGS = {lang.value: "// starter" for lang in Language}
STATEMENT = "# Title\n\nDo the thing."


def _meta(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "slug": "two-sum-count",
        "title": "Two Sum Count",
        "difficulty": "easy",
        "tags": ["arrays"],
        "company_slugs": [],
        "expected_complexity": "O(n)",
        "checker": "exact",
    }
    base.update(overrides)
    return base


def _tests() -> list[CodeCase]:
    return [
        CodeCase(name="sample_one", stdin="1\n", expected="1\n", hidden=False),
        CodeCase(name="empty_array", stdin="0\n", expected="0\n", hidden=True),
        CodeCase(name="n1e2", stdin="x", expected="y", hidden=True, size_class=2),
    ]


def _build(**kw: object) -> ProblemSeed:
    args: dict[str, object] = {
        "meta": _meta(),
        "statement_md": STATEMENT,
        "starter_files": LANGS,
        "tests": _tests(),
    }
    args.update(kw)
    return build_problem_seed(**args)  # type: ignore[arg-type,return-value]


def test_valid_seed_builds() -> None:
    """FR-CODE-2: a complete seed (six starters, visible + hidden + scale) validates."""
    seed = _build()
    assert seed.slug == "two-sum-count"
    assert seed.checker is Checker.EXACT


@pytest.mark.parametrize(
    "bad",
    [
        {"meta": _meta(slug="Two Sum")},
        {"meta": _meta(difficulty="extreme")},
        {"meta": _meta(checker="fuzzy")},
        {"meta": _meta(time_limit_ms=10)},
        {"meta": _meta(unknown_key=1)},
        {"statement_md": "   "},
        {"starter_files": {"python": "x"}},
    ],
)
def test_invalid_seed_metadata_is_rejected(bad: dict[str, object]) -> None:
    with pytest.raises(SeedValidationError):
        _build(**bad)


def test_missing_visible_or_hidden_tests_is_rejected() -> None:
    only_hidden = [t for t in _tests() if t.hidden]
    with pytest.raises(SeedValidationError, match="visible"):
        _build(tests=only_hidden)
    only_visible = [CodeCase(name="a", stdin="", expected="", hidden=False)]
    with pytest.raises(SeedValidationError, match="hidden"):
        _build(tests=only_visible)


def test_duplicate_and_bad_test_names_are_rejected() -> None:
    dup = [*_tests(), CodeCase(name="sample_one", stdin="", expected="", hidden=True)]
    with pytest.raises(SeedValidationError, match="unique"):
        _build(tests=dup)
    bad = [*_tests(), CodeCase(name="Has Space", stdin="", expected="", hidden=True)]
    with pytest.raises(SeedValidationError, match="invalid test name"):
        _build(tests=bad)


def test_scale_tests_must_be_hidden() -> None:
    tests = [
        *_tests()[:2],
        CodeCase(name="n1e3", stdin="", expected="", hidden=False, size_class=3),
    ]
    with pytest.raises(SeedValidationError, match="must be hidden"):
        _build(tests=tests)


def _problem(
    slug: str, difficulty: Difficulty, tags: tuple[str, ...], companies: tuple[str, ...] = ()
) -> ProblemMeta:
    return ProblemMeta(
        problem_id=UUID(int=abs(hash(slug)) % (2**64)),
        slug=slug,
        title=slug,
        statement_md="",
        difficulty=difficulty,
        tags=tags,
        company_slugs=companies,
        starter_code={},
        time_limit_ms=2000,
        memory_limit_mb=256,
        expected_complexity=None,
        checker=Checker.EXACT,
    )


CATALOG = [
    _problem("b-easy", Difficulty.EASY, ("arrays",)),
    _problem("a-easy", Difficulty.EASY, ("strings",)),
    _problem("hard-hash", Difficulty.HARD, ("hashing",), companies=("acme",)),
]


def test_selection_filters_by_difficulty_and_tags() -> None:
    """FR-CODE-2: assignment picks by difficulty and tag overlap."""
    session = UUID(int=7)
    chosen = select_problem(CATALOG, session_id=session, difficulty=Difficulty.HARD)
    assert chosen is not None
    assert chosen.slug == "hard-hash"
    none = select_problem(CATALOG, session_id=session, tags=("graphs",))
    assert none is None


def test_selection_prefers_company_then_falls_back_to_generic() -> None:
    session = UUID(int=7)
    preferred = select_problem(CATALOG, session_id=session, company_slug="acme")
    assert preferred is not None
    assert preferred.slug == "hard-hash"
    fallback = select_problem(CATALOG, session_id=session, company_slug="other")
    assert fallback is not None
    assert fallback.company_slugs == ()


def test_selection_is_stable_for_a_session() -> None:
    first = select_problem(CATALOG, session_id=UUID(int=42), difficulty=Difficulty.EASY)
    again = select_problem(CATALOG, session_id=UUID(int=42), difficulty=Difficulty.EASY)
    assert first == again
