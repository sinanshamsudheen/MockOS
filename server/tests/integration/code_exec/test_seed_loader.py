"""FR-CODE-2: the committed seeds validate and load through the real loader."""

from mockos.modules.code_exec.application.seed_loader import load_problems
from mockos.modules.code_exec.persistence.repositories import SqlProblemRepository
from mockos.shared.db import SessionFactory

from .conftest import SEEDS_ROOT

EXPECTED = {"two-sum-count", "max-subarray", "valid-parentheses"}


async def test_seeds_load_and_are_idempotent(clean_db: SessionFactory) -> None:
    repo = SqlProblemRepository(clean_db)
    slugs = await load_problems(SEEDS_ROOT, repo)
    assert set(slugs) == EXPECTED
    catalog = {p.slug: p for p in await repo.list_catalog()}
    assert set(catalog) == EXPECTED
    first_ids = {slug: p.problem_id for slug, p in catalog.items()}

    await load_problems(SEEDS_ROOT, repo)
    again = {p.slug: p.problem_id for p in await repo.list_catalog()}
    assert again == first_ids  # ids stable across reloads


async def test_each_seed_has_visible_hidden_and_scale_cases(clean_db: SessionFactory) -> None:
    repo = SqlProblemRepository(clean_db)
    await load_problems(SEEDS_ROOT, repo)
    for meta in await repo.list_catalog():
        cases = await repo.list_cases(meta.problem_id)
        visible = [c for c in cases if not c.hidden]
        hidden = [c for c in cases if c.hidden and c.size_class is None]
        scale = [c for c in cases if c.size_class is not None]
        assert visible, meta.slug
        assert hidden, meta.slug
        assert scale, meta.slug
        assert set(meta.starter_code) == {"python", "java", "cpp", "c", "javascript", "go"}
