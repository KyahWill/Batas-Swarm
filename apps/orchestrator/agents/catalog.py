"""Role catalog (doc 01 "Catalog and generation").

In-memory for local dev; the durable ledger home is Tablestore (doc 03).
Matching is stage one only (tag match); semantic fallback is
TODO(catalog-semantic-match) and needs the embedding index.
"""

from agents.seeds import SEED_DEFINITIONS
from schemas import AgentDefinition


def topic_overlap(issue_topics: list[str], definition_topics: list[str]) -> float:
    if not issue_topics:
        return 0.0
    overlap = set(issue_topics) & set(definition_topics)
    return len(overlap) / len(set(issue_topics))


class Catalog:
    def __init__(self):
        self._definitions: dict[str, AgentDefinition] = {}

    def register(self, definition: AgentDefinition) -> None:
        self._definitions[definition.id] = definition

    def get(self, definition_id: str) -> AgentDefinition | None:
        return self._definitions.get(definition_id)

    def active_specialists(self, domain: str | None = None) -> list[AgentDefinition]:
        return [
            d
            for d in self._definitions.values()
            if d.kind == "specialist"
            and d.status == "active"
            and (domain is None or (d.specialty and d.specialty.domain == domain))
        ]

    def match(
        self, domain: str, topics: list[str]
    ) -> tuple[AgentDefinition, float] | None:
        """Best active same-domain specialist by topic overlap, or None."""
        best: tuple[AgentDefinition, float] | None = None
        for definition in self.active_specialists(domain):
            score = topic_overlap(topics, definition.specialty.topics)
            if best is None or score > best[1]:
                best = (definition, score)
        return best

    def unique_id(self, base: str) -> str:
        if base not in self._definitions:
            return base
        ordinal = 2
        while f"{base}-{ordinal}" in self._definitions:
            ordinal += 1
        return f"{base}-{ordinal}"


def seeded_catalog() -> Catalog:
    catalog = Catalog()
    for definition in SEED_DEFINITIONS:
        catalog.register(definition)
    return catalog
