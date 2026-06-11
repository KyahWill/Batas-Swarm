from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from agents.catalog import Catalog
from agents.ceo import TriageResult, run_triage
from agents.intake import run_intake_turn
from config import Settings, get_settings
from dependencies import get_catalog, get_llm, get_session_store
from llm import QwenClient
from schemas import IntakePacket, Issue, Phase
from sessions import Session, SessionStore

router = APIRouter(prefix="/inquiry", tags=["inquiry"])

# Deterministic template (doc 13: statement + referral + disclaimer; the
# out-of-scope response is not model-generated).
OUT_OF_SCOPE_TEXT = (
    "Based on what you shared, this matter falls outside the areas this "
    "service covers (Philippine labor law and consumer protection), so I "
    "can't provide information on it. For help, you can approach the Public "
    "Attorney's Office (PAO) or your local Integrated Bar of the Philippines "
    "(IBP) chapter — both offer free legal aid. This service provides general "
    "legal information only, not legal advice."
)

SPECIALIST_PHASE_STUB = (
    "Specialists have been assigned and the analysis phase will follow — it "
    "is not implemented yet."
)


class InquiryRequest(BaseModel):
    utterance: str = Field(min_length=1, max_length=4000)
    locale: str | None = None
    region: str | None = None


class TurnRequest(BaseModel):
    utterance: str = Field(min_length=1, max_length=4000)


class IssueSummary(BaseModel):
    issue_id: str
    topic_tags: list[str]
    scope_summary: str
    status: str
    assigned_to: str | None
    routing: str | None
    scope_stretch: bool


class InquiryResponse(BaseModel):
    session_id: str
    phase: Phase
    reply: str
    intake_packet: IntakePacket | None = None
    issues: list[IssueSummary] | None = None


def _issue_summaries(issues: list[Issue]) -> list[IssueSummary]:
    return [
        IssueSummary(
            issue_id=i.issue_id,
            topic_tags=i.topic_tags,
            scope_summary=i.scope_summary,
            status=i.status,
            assigned_to=i.assigned_to,
            routing=i.routing,
            scope_stretch=i.scope_stretch,
        )
        for i in issues
    ]


def _triage_status_text(triage: TriageResult, catalog: Catalog) -> str:
    if triage.out_of_scope:
        return OUT_OF_SCOPE_TEXT

    lines = ["Your matter has been organized into the following issue(s):"]
    routing_labels = {
        "catalog_hit": "routed to",
        "generated": "routed to newly created",
        "scope_stretch": "routed (with a scope note) to",
    }
    for n, issue in enumerate(i for i in triage.issues if i.status == "assigned"):
        definition = catalog.get(issue.assigned_agent_def_id)
        name = definition.display_name if definition else issue.assigned_agent_def_id
        label = routing_labels.get(issue.routing, "routed to")
        lines.append(f"{n + 1}. {issue.scope_summary} — {label} {name}.")
    for summary in triage.dropped_issue_summaries:
        lines.append(f"Not pursued (flagged for counsel): {summary}")
    lines.append(SPECIALIST_PHASE_STUB)
    return "\n".join(lines)


def _require_configured(llm: QwenClient) -> None:
    if not llm.configured:
        raise HTTPException(
            status_code=503,
            detail="DASHSCOPE_API_KEY is not configured; see .env.example.",
        )


async def _run_turn(
    llm: QwenClient,
    catalog: Catalog,
    settings: Settings,
    session: Session,
    utterance: str,
) -> InquiryResponse:
    if session.phase == Phase.OUT_OF_SCOPE:
        return InquiryResponse(
            session_id=session.session_id,
            phase=session.phase,
            reply=OUT_OF_SCOPE_TEXT,
        )

    if session.phase != Phase.INTAKE:
        return InquiryResponse(
            session_id=session.session_id,
            phase=session.phase,
            reply=SPECIALIST_PHASE_STUB,
            intake_packet=session.intake_packet,
            issues=_issue_summaries(session.issues),
        )

    turn = await run_intake_turn(llm, session, utterance)
    if not turn.sufficient:
        return InquiryResponse(
            session_id=session.session_id,
            phase=session.phase,
            reply=turn.reply,
        )

    # Intake completed this turn: triage runs immediately (doc 05 — the
    # phases are autonomous; the user is not asked to trigger them).
    triage = await run_triage(llm, catalog, settings, session)
    return InquiryResponse(
        session_id=session.session_id,
        phase=session.phase,
        reply=f"{turn.reply}\n\n{_triage_status_text(triage, catalog)}",
        intake_packet=session.intake_packet,
        issues=_issue_summaries(session.issues) or None,
    )


@router.post("", response_model=InquiryResponse)
async def create_inquiry(
    request: InquiryRequest,
    llm: QwenClient = Depends(get_llm),
    catalog: Catalog = Depends(get_catalog),
    settings: Settings = Depends(get_settings),
    store: SessionStore = Depends(get_session_store),
):
    _require_configured(llm)
    session = store.create(locale=request.locale, region=request.region)
    return await _run_turn(llm, catalog, settings, session, request.utterance)


@router.post("/{session_id}/turns", response_model=InquiryResponse)
async def add_turn(
    session_id: str,
    request: TurnRequest,
    llm: QwenClient = Depends(get_llm),
    catalog: Catalog = Depends(get_catalog),
    settings: Settings = Depends(get_settings),
    store: SessionStore = Depends(get_session_store),
):
    _require_configured(llm)
    session = store.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Unknown session.")
    return await _run_turn(llm, catalog, settings, session, request.utterance)
