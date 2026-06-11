"""Agent Generator (doc 01 "Generation pipeline").

A templated prompt + deterministic validator, invoked by the CEO on a
catalog miss. The Generator sees the issue's abstract topics, never the
user's facts (no PII). Preambles, permission scope, and budget are fixed by
construction here — the model only proposes the editable parts.
"""

import json
from dataclasses import dataclass
from datetime import datetime, timezone

from agents.catalog import Catalog, topic_overlap
from agents.preambles import REQUIRED_PREAMBLES
from agents.tools import TOOL_REGISTRY
from config import Settings
from llm import ModelTier, QwenClient
from schemas import AgentDefinition, Generation, PermissionScope, Specialty

GENERATOR_INSTRUCTIONS = """\
You design a specialist agent definition for a Philippine legal-information \
multi-agent system. The catalog has no specialist covering this gap:

domain: {domain}
topics: {topics}

Available tools (grant only what the specialty plausibly needs):
{tools}

Respond with ONLY a JSON object, no markdown fences:
{{
  "display_name": "<e.g. 'Overseas Employment Specialist'>",
  "slug": "<kebab-case id ending in -specialist>",
  "system_prompt": "<2-4 sentences: the specialty, that the agent answers one \
assigned issue grounded in retrieved corpus text, emits claims for \
verification, and marks the issue incomplete rather than guessing>",
  "tool_grants": ["<subset of available tools>"]
}}
"""


@dataclass
class GenerationOutcome:
    definition: AgentDefinition | None
    rejection_reasons: list[str]


def validate_draft(
    draft: AgentDefinition, catalog: Catalog, settings: Settings
) -> list[str]:
    """The validation gate (doc 01). Returns rejection reasons, empty = accept."""
    reasons = []
    if draft.preamble_blocks != REQUIRED_PREAMBLES:
        reasons.append("preamble blocks altered")
    ungranted = set(draft.tool_grants) - TOOL_REGISTRY
    if ungranted:
        reasons.append(f"tools not in registry: {sorted(ungranted)}")
    if draft.permission_scope.egress != "none":
        reasons.append("specialists never have egress in v1")
    if not draft.specialty or draft.specialty.domain not in settings.corpus_domains:
        reasons.append("domain outside deployment corpus domains")
    if not draft.specialty or not draft.specialty.topics:
        reasons.append("empty topic set")
    if not draft.system_prompt.strip():
        reasons.append("empty system prompt")
    if draft.specialty:
        for existing in catalog.active_specialists(draft.specialty.domain):
            overlap = topic_overlap(draft.specialty.topics, existing.specialty.topics)
            if overlap >= settings.catalog_reuse_threshold:
                reasons.append(
                    f"duplicates active catalog entry '{existing.id}' "
                    f"(overlap {overlap:.2f})"
                )
                break
    return reasons


async def generate_definition(
    llm: QwenClient,
    catalog: Catalog,
    settings: Settings,
    session_id: str,
    domain: str,
    topics: list[str],
) -> GenerationOutcome:
    prompt = GENERATOR_INSTRUCTIONS.format(
        domain=domain,
        topics=", ".join(topics),
        tools="\n".join(f"- {tool}" for tool in sorted(TOOL_REGISTRY)),
    )
    result = await llm.complete(
        ModelTier.HIGH,
        [{"role": "user", "content": prompt}],
        json_output=True,
    )

    try:
        parsed = json.loads(result.text)
    except json.JSONDecodeError:
        return GenerationOutcome(None, ["generator output was not valid JSON"])
    if not isinstance(parsed, dict):
        return GenerationOutcome(None, ["generator output was not a JSON object"])

    slug = str(parsed.get("slug") or f"{domain}-{topics[0]}-specialist")
    raw_grants = parsed.get("tool_grants")
    draft = AgentDefinition(
        id=catalog.unique_id(slug),
        kind="specialist",
        display_name=str(parsed.get("display_name") or slug),
        specialty=Specialty(domain=domain, topics=topics),
        model_tier="high",
        preamble_blocks=list(REQUIRED_PREAMBLES),
        system_prompt=str(parsed.get("system_prompt") or ""),
        tool_grants=[str(t) for t in raw_grants] if isinstance(raw_grants, list) else [],
        permission_scope=PermissionScope(corpus_domains=[domain]),
        generation=Generation(
            source="generated",
            generated_by=session_id,
            generated_at=datetime.now(timezone.utc).isoformat(),
        ),
    )

    reasons = validate_draft(draft, catalog, settings)
    if reasons:
        return GenerationOutcome(None, reasons)
    catalog.register(draft)
    return GenerationOutcome(draft, [])
