from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from agents.intake import run_intake_turn
from dependencies import get_llm, get_session_store
from llm import QwenClient
from schemas import IntakePacket, Phase
from sessions import Session, SessionStore

router = APIRouter(prefix="/inquiry", tags=["inquiry"])


class InquiryRequest(BaseModel):
    utterance: str = Field(min_length=1, max_length=4000)
    locale: str | None = None
    region: str | None = None


class TurnRequest(BaseModel):
    utterance: str = Field(min_length=1, max_length=4000)


class InquiryResponse(BaseModel):
    session_id: str
    phase: Phase
    reply: str
    intake_packet: IntakePacket | None = None


def _require_configured(llm: QwenClient) -> None:
    if not llm.configured:
        raise HTTPException(
            status_code=503,
            detail="DASHSCOPE_API_KEY is not configured; see .env.example.",
        )


async def _run_turn(llm: QwenClient, session: Session, utterance: str) -> InquiryResponse:
    if session.phase != Phase.INTAKE:
        # Triage onward is not implemented yet; report the handoff seam.
        return InquiryResponse(
            session_id=session.session_id,
            phase=session.phase,
            reply=(
                "Intake is complete and your matter has been handed to triage. "
                "The triage and specialist phases are not implemented yet."
            ),
            intake_packet=session.intake_packet,
        )

    turn = await run_intake_turn(llm, session, utterance)
    return InquiryResponse(
        session_id=session.session_id,
        phase=session.phase,
        reply=turn.reply,
        intake_packet=session.intake_packet if turn.sufficient else None,
    )


@router.post("", response_model=InquiryResponse)
async def create_inquiry(
    request: InquiryRequest,
    llm: QwenClient = Depends(get_llm),
    store: SessionStore = Depends(get_session_store),
):
    _require_configured(llm)
    session = store.create(locale=request.locale, region=request.region)
    return await _run_turn(llm, session, request.utterance)


@router.post("/{session_id}/turns", response_model=InquiryResponse)
async def add_turn(
    session_id: str,
    request: TurnRequest,
    llm: QwenClient = Depends(get_llm),
    store: SessionStore = Depends(get_session_store),
):
    _require_configured(llm)
    session = store.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Unknown session.")
    return await _run_turn(llm, session, request.utterance)
