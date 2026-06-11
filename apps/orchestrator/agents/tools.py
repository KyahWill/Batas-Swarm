"""Tool registry (doc 01: the validation pass rejects grants not listed here).

Execution is not implemented yet; in dev these resolve to in-process
handlers later (doc 08), Function Compute in prod.
"""

TOOL_REGISTRY = {
    "statute.search",
    "statute.fetch",
    "compute.separation_pay",
    "compute.prescriptive_deadline",
}
