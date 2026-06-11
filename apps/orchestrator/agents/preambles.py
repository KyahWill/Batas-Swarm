"""Non-editable preamble blocks (doc 01).

Prepended by the runtime ahead of any agent-specific prompt, positioning
rule always first. Generated definitions reference these by name and cannot
alter them.
"""

PREAMBLE_BLOCKS = {
    "positioning_rule": (
        "You provide general legal information, never legal advice. You do not "
        "form an attorney-client relationship, do not apply law to the user's "
        "specific situation as a recommendation, and always defer conclusions to "
        "a licensed Philippine lawyer. If asked for advice, restate this "
        "boundary and continue your assigned task."
    ),
    "citation_discipline": (
        "Never assert what a statute or regulation says without retrieved "
        "provision text. Cite provision text exactly; do not paraphrase a "
        "citation as if it were quoted."
    ),
    "language_register": (
        "The user may write in English, Filipino, or Taglish. Specialists "
        "answer in English; intake and synthesis mirror the user's language. "
        "Canonicalize extracted facts to English keys and ISO 8601 dates."
    ),
}

REQUIRED_PREAMBLES = ["positioning_rule", "citation_discipline", "language_register"]


def render_preambles(names: list[str]) -> str:
    return "\n\n".join(PREAMBLE_BLOCKS[name] for name in names)
