"""Imports every module's ORM so ``Base.metadata`` is complete (Alembic, test fixtures).

Uses importlib with module paths so ``shared`` keeps no static import edge into modules.
"""

from __future__ import annotations

import importlib

ORM_MODULES = (
    "mockos.modules.identity.persistence.orm",
    "mockos.modules.interview.persistence.orm",
    "mockos.modules.evaluation.persistence.orm",
    "mockos.modules.code_exec.persistence.orm",
    "mockos.modules.corpus.persistence.orm",
)


def import_all_orm_models() -> None:
    for name in ORM_MODULES:
        importlib.import_module(name)
