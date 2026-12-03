"""FR-CORP-1: curated YAML item models and the verified rule (DATABASE.md §3.5)."""

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from mockos.modules.corpus.domain.curated import (
    CompanyFile,
    CuratedFile,
    CuratedQuestion,
)
from mockos.modules.corpus.domain.policy import verified_flag
from mockos.shared.types import Branch, Difficulty

SERVER = Path(__file__).resolve().parents[3]
SEEDS = SERVER / "seeds"
AXES = {
    "technical_depth",
    "problem_decomposition",
    "communication_clarity",
    "pressure_handling",
    "cultural_fit",
    "structured_thinking",
}


def _question(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "round_type": "DSA Round",
        "topic": "arrays",
        "difficulty": "easy",
        "prompt": "Find the duplicate in an array.",
    }
    return base | overrides


def test_question_item_normalises_company_and_round() -> None:
    item = CuratedQuestion.model_validate(_question(company="Amazon India", branch="cs"))
    assert item.company == "amazon-india"
    assert item.round_type == "dsa"
    assert item.branch is Branch.CS
    assert item.difficulty is Difficulty.EASY


def test_question_item_rejects_unknown_keys() -> None:
    with pytest.raises(ValidationError):
        CuratedQuestion.model_validate(_question(answer_key="secret"))


def test_question_item_requires_real_prompt() -> None:
    with pytest.raises(ValidationError):
        CuratedQuestion.model_validate(_question(prompt="hi"))


def test_company_radar_axes_are_fixed() -> None:
    raw = {
        "companies": [
            {
                "slug": "x",
                "name": "X",
                "tracks": ["faang"],
                "profile": {
                    "difficulty": "hard",
                    "radar_baseline": {"made_up_axis": 0.5},
                },
            }
        ]
    }
    with pytest.raises(ValidationError):
        CompanyFile.model_validate(raw)


def test_seed_companies_yaml_is_valid_and_complete() -> None:
    data = yaml.safe_load((SEEDS / "companies.yaml").read_text(encoding="utf-8"))
    companies = CompanyFile.model_validate(data).companies
    slugs = {c.slug for c in companies}
    assert len(companies) == 12
    expected = {
        "tcs-nqt",
        "infosys-infytq",
        "wipro-nlth",
        "cognizant-genc",
        "amazon-india",
        "google-india",
        "meta",
        "nvidia",
        "openai",
        "apple",
        "ece-path",
        "mech-path",
    }
    assert expected <= slugs
    for company in companies:
        assert set(company.profile.radar_baseline) == AXES
        assert company.profile.phase_plan, company.slug
        assert company.profile.round_types, company.slug
        assert company.profile.branches, company.slug


def test_seed_sample_corpus_references_known_companies() -> None:
    companies = {
        c.slug
        for c in CompanyFile.model_validate(
            yaml.safe_load((SEEDS / "companies.yaml").read_text(encoding="utf-8"))
        ).companies
    }
    sample_dir = SEEDS / "sample_corpus"
    files = sorted(sample_dir.glob("*.yaml"))
    assert files, "sample corpus is missing"
    total = 0
    for path in files:
        items = CuratedFile.model_validate(
            yaml.safe_load(path.read_text(encoding="utf-8"))
        ).questions
        total += len(items)
        for item in items:
            if item.company is not None:
                assert item.company in companies, path.name
    assert total >= 30


@pytest.mark.parametrize(
    ("flag", "company", "expected"),
    [(True, "tcs-nqt", True), (True, None, False), (False, "tcs-nqt", False)],
)
def test_verified_requires_flag_and_company(
    flag: bool, company: str | None, expected: bool
) -> None:
    assert verified_flag(flag, company) is expected
