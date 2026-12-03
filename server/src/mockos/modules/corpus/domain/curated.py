"""FR-CORP-1: curated YAML item models (seeds/companies.yaml, seeds/sample_corpus/*.yaml)."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from mockos.modules.corpus.domain.normalise import branch as parse_branch
from mockos.modules.corpus.domain.normalise import company_slug, round_type
from mockos.shared.types import AgentId, Branch, Difficulty, Phase

RADAR_AXES = frozenset(
    {
        "technical_depth",
        "problem_decomposition",
        "communication_clarity",
        "pressure_handling",
        "cultural_fit",
        "structured_thinking",
    }
)


class _Item(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class PhasePlanSeed(_Item):
    phase: Phase
    minutes: Annotated[int, Field(ge=1, le=180)]
    owner: AgentId


class CompanyProfileData(_Item):
    """``corpus.companies.profile`` JSON (RAG.md §1.3)."""

    difficulty: Difficulty = Difficulty.MEDIUM
    phase_plan: list[PhasePlanSeed] = Field(default_factory=list)
    round_types: list[str] = Field(default_factory=list)
    radar_baseline: dict[str, Annotated[float, Field(ge=0, le=1)]] = Field(default_factory=dict)
    behavioral_framework: str | None = None
    branches: list[Branch] = Field(default_factory=list)

    @field_validator("radar_baseline")
    @classmethod
    def _axes_only(cls, value: dict[str, float]) -> dict[str, float]:
        unknown = set(value) - RADAR_AXES
        if unknown:
            raise ValueError(f"unknown radar axes: {sorted(unknown)}")
        return value

    @field_validator("round_types")
    @classmethod
    def _normalise_rounds(cls, value: list[str]) -> list[str]:
        return [round_type(v) for v in value]


class CompanyData(_Item):
    slug: str
    name: str
    tracks: list[str] = Field(min_length=1)
    profile: CompanyProfileData

    @field_validator("slug")
    @classmethod
    def _slug(cls, value: str) -> str:
        return company_slug(value)


class CompanyFile(_Item):
    companies: list[CompanyData]


class CuratedQuestion(_Item):
    company: str | None = None
    branch: Branch | None = None
    round_type: str
    topic: Annotated[str, Field(min_length=1, max_length=120)]
    difficulty: Difficulty
    prompt: Annotated[str, Field(min_length=5, max_length=4000)]
    reference_notes: str | None = Field(default=None, max_length=4000)
    year: int | None = Field(default=None, ge=2000, le=2100)
    verified: bool = False

    @field_validator("company")
    @classmethod
    def _company(cls, value: str | None) -> str | None:
        return None if value is None else company_slug(value)

    @field_validator("round_type")
    @classmethod
    def _round(cls, value: str) -> str:
        return round_type(value)

    @field_validator("branch", mode="before")
    @classmethod
    def _branch(cls, value: object) -> object:
        return parse_branch(value) if isinstance(value, str) else value


class CuratedFile(_Item):
    questions: list[CuratedQuestion]
