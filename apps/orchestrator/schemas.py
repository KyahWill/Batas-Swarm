from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Phase(StrEnum):
    """Lifecycle phases of one inquiry (doc 05)."""

    INTAKE = "intake"
    TRIAGE = "triage"
    SPECIALIST_WORK = "specialist_work"
    VERIFICATION = "verification"
    SYNTHESIS = "synthesis"
    DONE = "done"
    FAILED = "failed"
    OUT_OF_SCOPE = "out_of_scope"


class FactRecord(BaseModel):
    """Canonicalized fact (intake.v1). English keys, ISO dates; fields vary by kind."""

    model_config = ConfigDict(extra="allow")

    kind: str


class IntakePacket(BaseModel):
    """intake.v1 payload (doc 02)."""

    session_id: str
    user_locale: str | None = None
    user_region: str | None = None
    facts: list[FactRecord] = Field(default_factory=list)
    raw_turns: list[dict] = Field(default_factory=list)
    sufficiency: str = "complete"  # "complete" | "gaps"
    gaps: list[str] = Field(default_factory=list)
