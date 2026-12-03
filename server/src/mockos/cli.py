"""Operator CLI (composition-root level, like ``bootstrap.py``).

    uv run python -m mockos.cli corpus seed            # companies + sample corpus
    uv run python -m mockos.cli corpus ingest <path>   # curated YAML file or directory
    uv run python -m mockos.cli code seed-problems     # problem seeds (also run at startup)

Needs ``DATABASE_URL``; corpus ingestion also needs ``OPENAI_API_KEY`` (embeddings).
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from mockos.bootstrap import SEEDS_ROOT, build_container
from mockos.modules.code_exec.application.seed_loader import load_problems
from mockos.modules.code_exec.persistence.repositories import SqlProblemRepository
from mockos.modules.corpus.application.services import CorpusService
from mockos.modules.corpus.providers.yaml_seeds import read_companies, read_curated_questions
from mockos.shared.config import get_settings


async def _run(args: argparse.Namespace) -> str:
    container = await build_container(get_settings())
    try:
        if container.session_factory is None:
            raise SystemExit("DATABASE_URL is not set")
        if args.area == "code":
            slugs = await load_problems(
                SEEDS_ROOT / "problems", SqlProblemRepository(container.session_factory)
            )
            return f"seeded problems: {len(slugs)}"
        corpus = container.registry.get(CorpusService)
        if args.command == "seed":
            companies = await corpus.load_companies(read_companies(SEEDS_ROOT / "companies.yaml"))
            stats = await corpus.ingest_curated(
                read_curated_questions(SEEDS_ROOT / "sample_corpus")
            )
            return f"companies: {companies}; questions: {stats}"
        stats = await corpus.ingest_curated(read_curated_questions(args.directory))
        return f"questions: {stats}"
    finally:
        await container.aclose()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="mockos")
    areas = parser.add_subparsers(dest="area", required=True)
    corpus = areas.add_parser("corpus").add_subparsers(dest="command", required=True)
    corpus.add_parser("seed")
    ingest = corpus.add_parser("ingest")
    ingest.add_argument("path")
    areas.add_parser("code").add_subparsers(dest="command", required=True).add_parser(
        "seed-problems"
    )
    args = parser.parse_args(argv)
    if getattr(args, "path", None):
        path = Path(args.path)
        args.directory = path if path.is_dir() else path.parent
    print(asyncio.run(_run(args)))


if __name__ == "__main__":
    main()
