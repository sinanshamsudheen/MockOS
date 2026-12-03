"""FR-CODE-3: the seed tests are verified by running each trusted Python reference solution
locally against every test case (visible, hidden and scale). Trusted seed code only: this is
never run for candidate code (CODE_EXECUTION.md §5)."""

import asyncio
import sys
from pathlib import Path

import pytest

from mockos.modules.code_exec.application.seed_loader import read_problem_seed
from mockos.modules.code_exec.domain.checkers import matches

from .conftest import SEEDS_ROOT

PROBLEMS = sorted(p for p in SEEDS_ROOT.iterdir() if (p / "solutions" / "python.py").is_file())


async def _run(solution: Path, stdin: str) -> str:
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        str(solution),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await asyncio.wait_for(proc.communicate(stdin.encode()), timeout=20)
    assert proc.returncode == 0, err.decode(errors="replace")
    return out.decode()


@pytest.mark.parametrize("problem", PROBLEMS, ids=lambda p: p.name)
async def test_reference_solution_passes_every_seed_test(problem: Path) -> None:
    seed = read_problem_seed(problem)
    solution = problem / "solutions" / "python.py"
    failures: list[str] = []
    for case in seed.tests:
        actual = await _run(solution, case.stdin)
        if not matches(seed.checker, case.expected, actual):
            failures.append(case.name)
    assert failures == [], f"{problem.name}: failing seed tests {failures}"
