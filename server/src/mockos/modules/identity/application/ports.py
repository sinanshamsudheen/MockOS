"""identity ports. ``ResumeParser`` is implemented in ``bootstrap.py`` over
``agents.public.AgentsFacade.parse_resume`` (identity is a leaf module)."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field


class ParsedProject(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    description: str | None = None
    tech_stack: list[str] = Field(default_factory=list)


class ParsedExperience(BaseModel):
    model_config = ConfigDict(frozen=True)

    company: str
    role: str | None = None
    duration: str | None = None
    highlights: list[str] = Field(default_factory=list)


class ParsedResume(BaseModel):
    model_config = ConfigDict(frozen=True)

    summary: str | None = None
    skills: list[str] = Field(default_factory=list)
    projects: list[ParsedProject] = Field(default_factory=list)
    experience: list[ParsedExperience] = Field(default_factory=list)


class ResumeParser(Protocol):
    async def parse(self, resume_text: str) -> ParsedResume: ...
