# ADR 0008 — Dispatcher as deterministic code, not a model-backed agent

- **Status:** Accepted
- **Date:** 2026-06-10
- **Deciders:** Project leads (hackathon submission scope)
- **Consulted:** —
- **Informed:** Implementation team

## Context

[01 — Agentic System](../software/01-agentic-system.md) lists the Dispatcher among the agent kinds with model tier `fast`. [02 — Communication](../software/02-communication.md) simultaneously states: *"the Dispatcher does not learn or decide — it is a routing function"* whose routing table is *"a snapshot of the catalog plus the in-flight issue assignments."* These two descriptions are in tension: a component that neither learns nor decides has no work for a model to do.

## Decision

The Dispatcher is implemented as a **deterministic routing function inside the orchestrator runtime** — plain code over the routing table, with no model turns and no model tier. It is treated like the Agent Generator: a system component, not a model-backed agent.

It **remains an addressable identity on the bus** (`producer.agent_id: dispatcher#1`), keeps its topic subscriptions from [02](../software/02-communication.md), and the bootstrap → steady-state handoff is still published on `session.governance` and recorded in the ledger. The envelope schema, topic layout, and the Track 3 "no single hub" narrative are unchanged — only the execution engine behind the identity changes.

## Consequences

### Positive

- Zero model cost and zero model latency on the routing hot path.
- Routing is exactly reproducible in replay — no sampling in the path.
- One less prompt to write, test, and guard with preamble blocks.

### Negative

- If routing ever genuinely needs judgement (ambiguous specialty overlap), that becomes a code change or a reopened decision rather than a prompt tweak. The catalog matcher's semantic-match fallback already covers the known ambiguous case.

### Neutral

- Docs that count "six agent kinds" remain accurate at the schema level: `kind: dispatcher` still exists in `AgentDefinition` for identity and grants purposes, with no `model_tier` resolution.

## Related

- [01 — Agentic System](../software/01-agentic-system.md) — agent-kind table amended.
- [02 — Communication](../software/02-communication.md) — steady-state topology this component serves.
- [ADR 0001](adr-0001-custom-agent-framework.md) — the thin framework this component lives in.
