"""CEO / Triage (doc 01 "The CEO control loop", doc 05 "Phase: Triage").

Decomposes the IntakePacket into issues, routes catalog-first with
generate-if-missed, enforces max_issues_per_session, and spawns
assignments. The CEO holds no domain knowledge and does not answer the
user; the router composes any user-visible status text.
"""

import json
import uuid
from dataclasses import dataclass, field

from agents.catalog import Catalog
from agents.generator import generate_definition
from config import Settings
from llm import ModelTier, QwenClient
from schemas import AgentDefinition, Issue, Phase
from sessions import Session

DECOMPOSITION_INSTRUCTIONS = """\
You are the triage orchestrator for a Philippine legal-information service. \
Decompose the intake facts below into distinct legal issues. You do not \
answer legal questions; you only decompose and tag.

In-scope domains: {domains}. Anything else is out of scope.

Current specialist coverage (you may introduce NEW snake_case topics within \
an in-scope domain when the facts warrant a sub-specialty not listed):
{coverage}

Rules:
- Each issue is one answerable legal question; do not merge unrelated questions.
- scope_summary is one neutral sentence framing the question, no advice.
- fact_indexes lists the 0-based indexes of the facts each issue relies on.
- If nothing is in scope, return an empty issues list with a short reason.

Intake facts (JSON array):
{facts}

Unresolved gaps from intake: {gaps}

Respond with ONLY a JSON object, no markdown fences:
{{
  "issues": [
    {{
      "domain": "<one of: {domains}>",
      "topics": ["<snake_case tag>", ...],
      "scope_summary": "<one sentence>",
      "fact_indexes": [0, 1]
    }}
  ],
  "out_of_scope_reason": "<short reason if issues is empty, else null>"
}}
"""


@dataclass
class TriageResult:
    out_of_scope: bool
    out_of_scope_reason: str | None = None
    issues: list[Issue] = field(default_factory=list)
    dropped_issue_summaries: list[str] = field(default_factory=list)


def _coverage_text(catalog: Catalog) -> str:
    lines = []
    for definition in catalog.active_specialists():
        lines.append(
            f"- {definition.specialty.domain}: "
            + ", ".join(definition.specialty.topics)
        )
    return "\n".join(lines)


def _spawn(session: Session, issue: Issue, definition: AgentDefinition) -> None:
    ordinal = sum(
        1 for i in session.issues if i.assigned_agent_def_id == definition.id
    ) + 1
    issue.assigned_to = f"{definition.id}#{ordinal}"
    issue.assigned_agent_def_id = definition.id
    issue.assigned_agent_def_version = definition.version
    issue.status = "assigned"


async def run_triage(
    llm: QwenClient, catalog: Catalog, settings: Settings, session: Session
) -> TriageResult:
    packet = session.intake_packet
    prompt = DECOMPOSITION_INSTRUCTIONS.format(
        domains=", ".join(settings.corpus_domains),
        coverage=_coverage_text(catalog),
        facts=json.dumps([f.model_dump() for f in packet.facts]),
        gaps=json.dumps(packet.gaps) if packet.gaps else "none",
    )
    result = await llm.complete(
        ModelTier.HIGH,
        [{"role": "user", "content": prompt}],
        json_output=True,
    )
    session.input_tokens += result.input_tokens
    session.output_tokens += result.output_tokens

    try:
        parsed = json.loads(result.text)
    except json.JSONDecodeError:
        parsed = {}
    raw_issues = parsed.get("issues") if isinstance(parsed, dict) else None
    if not isinstance(raw_issues, list):
        raw_issues = []

    candidates = []
    for raw in raw_issues:
        if not isinstance(raw, dict):
            continue
        domain = str(raw.get("domain") or "")
        if domain not in settings.corpus_domains:
            continue
        topics = [str(t) for t in raw.get("topics") or [] if t]
        fact_indexes = [
            i
            for i in (raw.get("fact_indexes") or [])
            if isinstance(i, int) and 0 <= i < len(packet.facts)
        ]
        candidates.append(
            Issue(
                issue_id=uuid.uuid4().hex[:12],
                session_id=session.session_id,
                domain=domain,
                topics=topics,
                scope_summary=str(raw.get("scope_summary") or ""),
                facts_ref=[f"intake_packet.facts#{i}" for i in fact_indexes],
            )
        )

    if not candidates:
        session.phase = Phase.OUT_OF_SCOPE
        reason = None
        if isinstance(parsed, dict) and parsed.get("out_of_scope_reason"):
            reason = str(parsed["out_of_scope_reason"])
        return TriageResult(out_of_scope=True, out_of_scope_reason=reason)

    # Budget gate (doc 05): dropped issues become open questions for counsel,
    # not silent omissions.
    dropped_summaries = []
    if len(candidates) > settings.max_issues_per_session:
        for dropped in candidates[settings.max_issues_per_session :]:
            dropped.status = "dropped"
            dropped_summaries.append(dropped.scope_summary)
            session.gaps.append(f"issue dropped at triage budget gate: {dropped.scope_summary}")
        candidates = candidates[: settings.max_issues_per_session]

    # Routing decisions complete before any specialist starts (doc 05 keeps
    # catalog writes race-free); spawning here is just record-keeping.
    for issue in candidates:
        session.issues.append(issue)
        match = catalog.match(issue.domain, issue.topics)
        if match and match[1] >= settings.catalog_reuse_threshold:
            issue.routing = "catalog_hit"
            _spawn(session, issue, match[0])
            continue

        outcome = await generate_definition(
            llm, catalog, settings, session.session_id, issue.domain, issue.topics
        )
        if outcome.definition is not None:
            issue.routing = "generated"
            _spawn(session, issue, outcome.definition)
            continue

        # Rejection fallback (doc 01): nearest same-domain specialist with a
        # scope-stretch warning surfaced in the case summary, else drop.
        session.gaps.append(
            f"generation rejected for issue '{issue.scope_summary}': "
            + "; ".join(outcome.rejection_reasons)
        )
        if match:
            issue.routing = "scope_stretch"
            issue.scope_stretch = True
            _spawn(session, issue, match[0])
        else:
            issue.status = "dropped"
            dropped_summaries.append(issue.scope_summary)
            session.gaps.append(
                f"issue dropped, no routable specialist: {issue.scope_summary}"
            )

    assigned = [i for i in session.issues if i.status == "assigned"]
    if not assigned:
        session.phase = Phase.OUT_OF_SCOPE
        return TriageResult(
            out_of_scope=True,
            out_of_scope_reason="no issue could be routed to a specialist",
            dropped_issue_summaries=dropped_summaries,
        )

    session.phase = Phase.SPECIALIST_WORK
    return TriageResult(
        out_of_scope=False,
        issues=list(session.issues),
        dropped_issue_summaries=dropped_summaries,
    )
