"""Reads curated seed files (seeds/companies.yaml, seeds/sample_corpus/*.yaml) into validated
domain items. File I/O lives here so the application layer stays I/O-free at the edges."""

from __future__ import annotations

from pathlib import Path

import yaml

from mockos.modules.corpus.domain.curated import (
    CompanyData,
    CompanyFile,
    CuratedFile,
    CuratedQuestion,
)


def read_companies(path: Path) -> list[CompanyData]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return CompanyFile.model_validate(data).companies


def read_curated_questions(directory: Path) -> list[CuratedQuestion]:
    items: list[CuratedQuestion] = []
    for path in sorted(directory.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        items.extend(CuratedFile.model_validate(data).questions)
    return items
