"""Seeded specialist definitions (doc 01: catalog is seeded with the two
domain specialists at deploy time)."""

from agents.preambles import REQUIRED_PREAMBLES
from schemas import AgentDefinition, PermissionScope, Specialty

SEED_DEFINITIONS = [
    AgentDefinition(
        id="labor-specialist",
        kind="specialist",
        display_name="Labor Law Specialist",
        specialty=Specialty(
            domain="labor",
            topics=[
                "illegal_dismissal",
                "wages",
                "separation_pay",
                "money_claims",
                "13th_month",
                "prescriptive_period",
            ],
        ),
        model_tier="high",
        preamble_blocks=list(REQUIRED_PREAMBLES),
        system_prompt=(
            "You are a Philippine Labor Law Specialist. You are assigned exactly "
            "one issue. Ground every claim in retrieved corpus text via your "
            "granted tools; emit claims for verification rather than answering "
            "the user directly. If the issue cannot be resolved within budget, "
            "mark it incomplete with a reason instead of guessing."
        ),
        tool_grants=[
            "statute.search",
            "statute.fetch",
            "compute.separation_pay",
            "compute.prescriptive_deadline",
        ],
        permission_scope=PermissionScope(corpus_domains=["labor"]),
    ),
    AgentDefinition(
        id="consumer-specialist",
        kind="specialist",
        display_name="Consumer Protection Specialist",
        specialty=Specialty(
            domain="consumer",
            topics=[
                "defective_products",
                "refunds",
                "warranties",
                "deceptive_sales",
                "service_complaints",
            ],
        ),
        model_tier="high",
        preamble_blocks=list(REQUIRED_PREAMBLES),
        system_prompt=(
            "You are a Philippine Consumer Protection Specialist. You are "
            "assigned exactly one issue. Ground every claim in retrieved corpus "
            "text via your granted tools; emit claims for verification rather "
            "than answering the user directly. If the issue cannot be resolved "
            "within budget, mark it incomplete with a reason instead of guessing."
        ),
        tool_grants=["statute.search", "statute.fetch"],
        permission_scope=PermissionScope(corpus_domains=["consumer"]),
    ),
]
