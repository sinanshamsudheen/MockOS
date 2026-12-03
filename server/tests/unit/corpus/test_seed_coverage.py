"""FR-CORP-5: the company seed set covers every row of PRD §5.9's coverage table, with the
branches the PRD lists, a full six-axis radar baseline and a phase plan."""

from __future__ import annotations

from pathlib import Path

import pytest

from mockos.modules.corpus.domain.curated import CompanyData
from mockos.modules.corpus.providers.yaml_seeds import read_companies

SEEDS = Path(__file__).resolve().parents[3] / "seeds" / "companies.yaml"
RADAR_AXES = {
    "technical_depth",
    "problem_decomposition",
    "communication_clarity",
    "pressure_handling",
    "cultural_fit",
    "structured_thinking",
}
#: PRD §5.9 table: company/track -> branches.
PRD_COVERAGE: dict[str, set[str]] = {
    "tcs-nqt": {"cs", "ece", "mech"},
    "infosys-infytq": {"cs", "ece"},
    "wipro-nlth": {"cs", "ece", "mech"},
    "cognizant-genc": {"cs", "ece", "mech"},
    "amazon-india": {"cs"},
    "google-india": {"cs"},
    "meta": {"cs"},
    "nvidia": {"cs", "ece"},
    "openai": {"cs"},
    "apple": {"cs", "ece"},
    "ece-path": {"ece"},
    "mech-path": {"mech"},
}


@pytest.fixture(scope="module")
def companies() -> dict[str, CompanyData]:
    return {c.slug: c for c in read_companies(SEEDS)}


def test_every_prd_company_or_track_is_seeded(companies: dict[str, CompanyData]) -> None:
    """FR-CORP-5: all coverage-table rows exist."""
    assert set(PRD_COVERAGE) <= set(companies)


@pytest.mark.parametrize(("slug", "branches"), sorted(PRD_COVERAGE.items()))
def test_company_profile_matches_prd(
    companies: dict[str, CompanyData], slug: str, branches: set[str]
) -> None:
    """FR-CORP-5 / FR-MODE-3 / FR-XRAY-3: branches per PRD, phase plan, full radar baseline."""
    company = companies[slug]
    profile = company.profile
    assert {str(b) for b in profile.branches} == branches
    assert profile.phase_plan, f"{slug} has no phase plan"
    assert set(profile.radar_baseline) == RADAR_AXES
    assert all(0 <= v <= 1 for v in profile.radar_baseline.values())


def test_amazon_uses_leadership_principles(companies: dict[str, CompanyData]) -> None:
    """FR-MODE-3: company behavioural framework (Amazon LPs) drives HR probing."""
    framework = companies["amazon-india"].profile.behavioral_framework
    assert framework is not None
    assert "leadership" in framework.lower()
