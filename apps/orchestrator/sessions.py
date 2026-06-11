import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from schemas import FactRecord, IntakePacket, Issue, Phase


@dataclass
class Session:
    session_id: str
    phase: Phase = Phase.INTAKE
    user_locale: str | None = None
    user_region: str | None = None
    turns: list[dict] = field(default_factory=list)  # {"role", "content"}
    facts: list[FactRecord] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    intake_packet: IntakePacket | None = None
    issues: list[Issue] = field(default_factory=list)
    out_of_scope_reason: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class SessionStore:
    """In-memory session store for local dev. Swap for Redis/Tablestore (doc 03)."""

    def __init__(self):
        self._sessions: dict[str, Session] = {}

    def create(self, locale: str | None = None, region: str | None = None) -> Session:
        session = Session(
            session_id=uuid.uuid4().hex,
            user_locale=locale,
            user_region=region,
        )
        self._sessions[session.session_id] = session
        return session

    def get(self, session_id: str) -> Session | None:
        return self._sessions.get(session_id)
