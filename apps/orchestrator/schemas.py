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


class Specialty(BaseModel):
    domain: str
    topics: list[str] = Field(default_factory=list)


class PermissionScope(BaseModel):
    corpus_domains: list[str] = Field(default_factory=list)
    max_tool_calls_per_turn: int = 6
    max_turns_per_issue: int = 8
    egress: str = "none"


class Budget(BaseModel):
    max_input_tokens: int = 16000
    max_output_tokens: int = 2000


class Generation(BaseModel):
    source: str = "seeded"  # seeded | generated
    generated_by: str | None = None  # session_id if source=generated
    generated_at: str | None = None
    parent_definition: str | None = None


class AgentDefinition(BaseModel):
    """AgentDefinition v1 (doc 01)."""

    id: str
    version: int = 1
    kind: str  # intake | ceo | dispatcher | specialist | verifier | synthesizer
    display_name: str
    specialty: Specialty | None = None
    model_tier: str = "high"
    preamble_blocks: list[str] = Field(default_factory=list)
    system_prompt: str = ""
    tool_grants: list[str] = Field(default_factory=list)
    permission_scope: PermissionScope = Field(default_factory=PermissionScope)
    budget: Budget = Field(default_factory=Budget)
    generation: Generation = Field(default_factory=Generation)
    status: str = "active"  # active | deprecated | quarantined


class Issue(BaseModel):
    """issue.v1 payload (doc 02). topic_tags = [domain, *topics]."""

    issue_id: str
    session_id: str
    domain: str
    topics: list[str] = Field(default_factory=list)
    scope_summary: str
    facts_ref: list[str] = Field(default_factory=list)
    assigned_to: str | None = None  # agent instance id, e.g. labor-specialist#1
    assigned_agent_def_id: str | None = None
    assigned_agent_def_version: int | None = None
    routing: str | None = None  # catalog_hit | generated | scope_stretch
    scope_stretch: bool = False
    status: str = "open"  # open | assigned | dropped

    @property
    def topic_tags(self) -> list[str]:
        return [self.domain, *self.topics]


class IntakePacket(BaseModel):
    """intake.v1 payload (doc 02)."""

    session_id: str
    user_locale: str | None = None
    user_region: str | None = None
    facts: list[FactRecord] = Field(default_factory=list)
    raw_turns: list[dict] = Field(default_factory=list)
    sufficiency: str = "complete"  # "complete" | "gaps"
    gaps: list[str] = Field(default_factory=list)
