"""Seed loader: reads ``server/seeds/problems/<slug>/`` and upserts problems + test cases.

File I/O lives here (application); validation is pure (domain/seeds.py)."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import yaml

from mockos.modules.code_exec.application.ports import ProblemRepository
from mockos.modules.code_exec.domain.errors import SeedValidationError
from mockos.modules.code_exec.domain.models import CodeCase
from mockos.modules.code_exec.domain.seeds import ProblemSeed, build_problem_seed
from mockos.shared.types import Language

_SCALE_STEM = re.compile(r"^n1e(\d+)$")


def _read_cases(directory: Path, *, hidden: bool) -> list[CodeCase]:
    if not directory.is_dir():
        return []
    cases: list[CodeCase] = []
    for in_path in sorted(directory.glob("*.in")):
        out_path = in_path.with_suffix(".out")
        if not out_path.is_file():
            raise SeedValidationError(f"{in_path}: missing matching .out file")
        cases.append(
            CodeCase(
                name=in_path.stem,
                stdin=in_path.read_text(encoding="utf-8"),
                expected=out_path.read_text(encoding="utf-8"),
                hidden=hidden,
            )
        )
    return cases


def _read_scale(directory: Path) -> list[CodeCase]:
    if not directory.is_dir():
        return []
    cases: list[CodeCase] = []
    for in_path in sorted(directory.glob("*.in")):
        match = _SCALE_STEM.match(in_path.stem)
        if match is None:
            raise SeedValidationError(f"{in_path}: scale tests must be named n1e<k>.in")
        out_path = in_path.with_suffix(".out")
        if not out_path.is_file():
            raise SeedValidationError(f"{in_path}: missing matching .out file")
        cases.append(
            CodeCase(
                name=in_path.stem,
                stdin=in_path.read_text(encoding="utf-8"),
                expected=out_path.read_text(encoding="utf-8"),
                hidden=True,
                size_class=int(match.group(1)),
            )
        )
    return cases


def read_problem_seed(directory: Path) -> ProblemSeed:
    """Parse one problem directory into a validated ``ProblemSeed`` (blocking I/O)."""
    meta_path = directory / "problem.yaml"
    if not meta_path.is_file():
        raise SeedValidationError(f"{directory}: missing problem.yaml")
    meta: object = yaml.safe_load(meta_path.read_text(encoding="utf-8"))
    if not isinstance(meta, dict):
        raise SeedValidationError(f"{meta_path}: must be a mapping")
    if meta.get("slug") != directory.name:
        raise SeedValidationError(f"{meta_path}: slug must equal the directory name")

    starters: dict[str, str] = {}
    for lang in Language:
        matches = sorted((directory / "starter").glob(f"{lang.value}.*"))
        if len(matches) != 1:
            raise SeedValidationError(f"{directory.name}: expected one starter for {lang.value}")
        starters[lang.value] = matches[0].read_text(encoding="utf-8")

    tests = [
        *_read_cases(directory / "tests" / "visible", hidden=False),
        *_read_cases(directory / "tests" / "hidden", hidden=True),
        *_read_scale(directory / "tests" / "scale"),
    ]
    return build_problem_seed(
        meta={str(k): v for k, v in meta.items()},
        statement_md=(directory / "statement.md").read_text(encoding="utf-8"),
        starter_files=starters,
        tests=tests,
    )


def _problem_directories(root: Path) -> list[Path]:
    return sorted(p for p in root.iterdir() if p.is_dir())


async def load_problems(root: Path, problems: ProblemRepository) -> list[str]:
    """Validate and upsert every problem under ``root``. Returns the loaded slugs."""
    directories = await asyncio.to_thread(_problem_directories, root)
    slugs: list[str] = []
    for directory in directories:
        seed = await asyncio.to_thread(read_problem_seed, directory)
        await problems.upsert_problem(seed)
        slugs.append(seed.slug)
    return slugs
