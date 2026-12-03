"""FR-CORP-1, FR-CORP-5: the shipped seeds load into Postgres in the documented order
(companies first, then curated questions that reference them)."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import func, select, text
from tests.integration.corpus.conftest import build_wiring

from mockos.modules.corpus.providers.yaml_seeds import read_companies, read_curated_questions
from mockos.shared.db import SessionFactory

SEEDS = Path(__file__).resolve().parents[3] / "seeds"


async def test_seed_files_load_into_database(clean_db: SessionFactory) -> None:
    """FR-CORP-1: companies.yaml and sample_corpus/*.yaml ingest without FK or dedupe surprises."""
    wiring = build_wiring(clean_db)
    companies = read_companies(SEEDS / "companies.yaml")
    questions = read_curated_questions(SEEDS / "sample_corpus")
    assert await wiring.service.load_companies(companies) == 12
    stats = await wiring.service.ingest_curated(questions)
    assert stats.inserted == len(questions)
    assert stats.merged == 0
    async with clean_db() as s:
        count = await s.scalar(select(func.count()).select_from(text("corpus.questions")))
        sources = await s.execute(text("SELECT DISTINCT source::text FROM corpus.questions"))
    assert count == len(questions) >= 30
    assert {row[0] for row in sources} == {"curated"}
