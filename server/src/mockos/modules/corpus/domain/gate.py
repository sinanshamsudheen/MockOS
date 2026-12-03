"""FR-CORP-4: contribution quality gate decision (RAG.md §3). Pure, no I/O."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mockos.shared.types import ContributionStatus


class GateThresholds(BaseModel):
    model_config = ConfigDict(frozen=True)

    accept_min: float = Field(ge=0, le=1)
    reject_below: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _not_inverted(self) -> GateThresholds:
        if self.reject_below > self.accept_min:
            raise ValueError("reject_below must not exceed accept_min")
        return self


def decide(
    completeness: float, specificity: float, thresholds: GateThresholds
) -> ContributionStatus:
    """Both scores >= accept_min -> accepted; any < reject_below -> rejected; else review."""
    if completeness >= thresholds.accept_min and specificity >= thresholds.accept_min:
        return ContributionStatus.ACCEPTED
    if completeness < thresholds.reject_below or specificity < thresholds.reject_below:
        return ContributionStatus.REJECTED
    return ContributionStatus.NEEDS_REVIEW
