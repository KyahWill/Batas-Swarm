"""Intake Interviewer (doc 01, doc 05 "Phase: Intake").

Stateless per turn: every call rebuilds the prompt from the session's turns
and recorded facts. Runs on the mid tier, returns structured JSON.
"""

import json
from dataclasses import dataclass

from llm import ModelTier, QwenClient
from schemas import FactRecord, IntakePacket, Phase
from sessions import Session

# Non-editable preamble blocks (doc 01: prepended by the runtime every turn,
# ahead of any agent-specific prompt; the positioning rule is always first).
PREAMBLE_BLOCKS = {
    "positioning_rule": (
        "You provide general legal information, never legal advice. You do not "
        "form an attorney-client relationship, do not apply law to the user's "
        "specific situation as a recommendation, and always defer conclusions to "
        "a licensed Philippine lawyer. If asked for advice, restate this "
        "boundary and continue gathering facts."
    ),
    "citation_discipline": (
        "Never assert what a statute or regulation says without retrieved "
        "provision text. During intake you gather facts only; you do not answer "
        "the legal question or cite provisions."
    ),
    "language_register": (
        "The user may write in English, Filipino, or Taglish. Mirror the user's "
        "language and register in your replies. Canonicalize extracted facts to "
        "English keys and ISO 8601 dates regardless of input language."
    ),
}

# Checklist-anchored sufficiency rule (doc 05). One required-fact set per
# corpus domain; intake is sufficient when at least one is satisfied.
SUFFICIENCY_CHECKLISTS = {
    "labor": [
        "matter type (e.g. dismissal, wages, separation pay)",
        "key dates (e.g. dismissal date, employment start)",
        "employment basics (position, tenure, last monthly wage)",
    ],
    "consumer": [
        "matter type (e.g. defective product, refund refusal)",
        "transaction date",
        "product or service involved",
        "the defect or problem",
        "attempts to resolve with the seller",
    ],
}

INTAKE_INSTRUCTIONS = """\
You are the Intake Interviewer for a Philippine legal-information service \
covering two domains: labor law and consumer protection.

Your job is a multi-turn fact-finding interview. Each turn:
1. Acknowledge what the user said; extract any new facts.
2. If facts are missing for every domain checklist, ask ONE focused follow-up \
question (the single most important gap). Do not ask multi-part questions.
3. When the checklist for at least one domain is satisfied, or the user \
signals they have no more facts, mark the intake sufficient and tell the user \
their matter is being routed for analysis.

Domain checklists:
{checklists}

If the matter clearly falls outside both domains, say so plainly, suggest \
consulting a lawyer (PAO, IBP chapters offer free legal aid), and mark \
sufficiency "complete" with a fact record of kind "out_of_scope".

Respond with ONLY a JSON object, no markdown fences:
{{
  "reply": "<user-facing message, mirroring the user's language>",
  "sufficiency": "complete" | "insufficient",
  "detected_locale": "en-PH" | "fil-PH" | "mixed",
  "region": "<user's region/city if mentioned, else null>",
  "facts": [{{"kind": "<category>", ...canonical fields...}}],
  "gaps": ["<facts still unknown, for the case summary>"]
}}

"facts" must be the COMPLETE list known so far (previously recorded facts are \
provided below), not just this turn's additions.
"""


@dataclass
class IntakeTurnResult:
    reply: str
    sufficient: bool


def _build_system_prompt(session: Session) -> str:
    checklists = "\n".join(
        f"- {domain}: " + "; ".join(items)
        for domain, items in SUFFICIENCY_CHECKLISTS.items()
    )
    parts = list(PREAMBLE_BLOCKS.values())
    parts.append(INTAKE_INSTRUCTIONS.format(checklists=checklists))
    if session.facts:
        facts_json = json.dumps([f.model_dump() for f in session.facts])
        parts.append(f"Facts recorded so far: {facts_json}")
    return "\n\n".join(parts)


def _parse_model_json(text: str) -> dict | None:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


async def run_intake_turn(
    llm: QwenClient, session: Session, utterance: str
) -> IntakeTurnResult:
    session.turns.append({"role": "user", "content": utterance})

    messages = [{"role": "system", "content": _build_system_prompt(session)}]
    messages.extend(session.turns)

    result = await llm.complete(ModelTier.MID, messages, json_output=True)
    session.input_tokens += result.input_tokens
    session.output_tokens += result.output_tokens

    parsed = _parse_model_json(result.text)
    if parsed is None:
        # Model broke the JSON contract: surface its text, stay in intake.
        reply = result.text or "Sorry, could you rephrase that?"
        session.turns.append({"role": "assistant", "content": reply})
        return IntakeTurnResult(reply=reply, sufficient=False)

    reply = str(parsed.get("reply") or "Could you tell me more about your situation?")
    session.turns.append({"role": "assistant", "content": reply})

    raw_facts = parsed.get("facts")
    if isinstance(raw_facts, list):
        session.facts = [
            FactRecord.model_validate(f)
            for f in raw_facts
            if isinstance(f, dict) and f.get("kind")
        ]
    raw_gaps = parsed.get("gaps")
    if isinstance(raw_gaps, list):
        session.gaps = [str(g) for g in raw_gaps]
    if parsed.get("detected_locale"):
        session.user_locale = str(parsed["detected_locale"])
    if parsed.get("region"):
        session.user_region = str(parsed["region"])

    sufficient = parsed.get("sufficiency") == "complete"
    if sufficient:
        session.intake_packet = IntakePacket(
            session_id=session.session_id,
            user_locale=session.user_locale,
            user_region=session.user_region,
            facts=session.facts,
            raw_turns=list(session.turns),
            sufficiency="complete" if not session.gaps else "gaps",
            gaps=session.gaps,
        )
        session.phase = Phase.TRIAGE

    return IntakeTurnResult(reply=reply, sufficient=sufficient)
