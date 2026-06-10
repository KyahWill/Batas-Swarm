# ADR 0001 — Custom thin agent framework

- **Status:** Accepted
- **Date:** 2026-06-10
- **Deciders:** Project leads (hackathon submission scope)
- **Consulted:** —
- **Informed:** Implementation team

## Context

We need an agent runtime that supports six agent kinds (Intake, CEO, Dispatcher, Specialist, Verifier, Synthesizer), a self-growing role catalog, an adversarial verification dialogue, sandboxed tool calls, and replayable sessions. Track 3 of the hackathon explicitly rewards measurable swarm dynamics, so the runtime's behavior must be observable and tunable. The full agent layer is specified in [01 — Agentic System](../software/01-agentic-system.md).

Three off-the-shelf options were on the table:

- **LangGraph** — graph-structured orchestration with built-in state objects.
- **A Qwen Cloud-native agent framework** (if available with the right surface) — tightest integration with the inference provider.
- **A custom, thin first-party framework** — minimal abstractions over a typed message envelope, an explicit control loop, and an explicit tool-calling contract.

## Decision drivers

| Driver | Weight | Notes |
|---|---|---|
| Replay and audit | high | Verification traces must reconstruct exactly; arbitrary framework state would complicate this. |
| Catalog dynamics | high | The catalog-first / generate-if-missed policy is novel enough that a framework's "agent registry" abstraction might not fit. |
| Multi-model tier mapping | high | The framework must let us pin `high` / `mid` / `fast` tiers per agent with a per-session model id snapshot. |
| Sandbox boundary | high | Tool execution is isolated in Function Compute, not in-process; the framework cannot assume local tool dispatch. |
| Time-to-demo | medium | A small custom framework can be authored in the hackathon timeline; a large one cannot. |
| Track 3 narrative | medium | Judges respond well to "we built the orchestration layer to fit the swarm dynamics" — provided we then show the dynamics. |
| Future portability | low | This is a hackathon submission; portability to other frameworks is welcome but not required. |

## Considered options

### Option 1 — LangGraph

**Pros**

- Mature graph abstraction maps cleanly onto phase transitions.
- Built-in state object and checkpointing.
- Active community and examples.

**Cons**

- Couples us to the framework's choices about state, retries, and tool dispatch — some of which conflict with the FC sandbox boundary.
- A specialist whose tool calls happen in a different process (FC) is awkward to express; we would write adapter layers and then have two execution models.
- Catalog dynamics with on-the-fly generation are not a native concept; we would build it on top anyway.
- Replay requires our own discipline around graph version pinning.

### Option 2 — Qwen Cloud-native agent framework

**Pros**

- Best-case alignment with the inference provider.
- Potentially shorter path to working tool calling.

**Cons**

- Surface and stability not yet confirmed against https://docs.qwencloud.com; `TODO(verify-docs)`.
- Likely opinionated about catalog and tool dispatch in ways that may or may not fit.
- Couples the architecture to one provider's framework choices in a way the explicit Qwen-Cloud-for-inference + Alibaba-Cloud-for-everything-else split does not require.

### Option 3 — Custom thin framework

**Pros**

- Exactly fits the design: typed messages, stateless agent turns, explicit tool grants, replay by message log.
- Catalog and Agent Generator are first-class, not bolted on.
- FC sandbox boundary is straightforward — agents call MCP tools over HTTPS; nothing about the framework assumes local dispatch.
- Multi-tier model mapping is a function of `AgentDefinition.model_tier` resolved at session start.
- Easier to instrument for the Track 3 metrics (`challenge_rate`, `mean_rounds_per_claim`, `catalog_reuse_rate`).

**Cons**

- We carry the maintenance.
- No community ecosystem to lean on; no plug-in patterns.
- Risk of reinventing standard abstractions worse than they exist elsewhere.

## Decision

**Adopt Option 3 — a custom thin first-party framework.** Borrow well-understood concepts (control loop, typed state, tool-calling contract) where they earn their place; do not adopt a third-party agent framework as a hard dependency.

The framework's surface is intentionally small:

- `AgentDefinition` schema with non-editable preamble blocks ([01](../software/01-agentic-system.md)).
- A pure-function agent turn: `(definition, inbox, memory snapshot) → (outbox, memory writes, tool calls)`.
- An explicit MCP tool-calling contract ([04](../software/04-sandboxed-tool-runs.md)).
- A typed message envelope on a pub/sub bus ([02](../software/02-communication.md)).
- A durable ledger and working-memory blackboard ([03](../software/03-shared-memory.md)).

## Consequences

### Positive

- The catalog dynamic and the verification protocol are expressible directly, without adapter layers.
- Replay is well-defined: a session replays from its `message_log` plus its `AgentDefinition` snapshot.
- Instrumentation lands at the framework's call sites, which keeps the swarm-health metrics consistent.
- No framework upgrade exposure during the hackathon window.

### Negative

- We carry the cost of authoring and maintaining the runtime.
- We may rediscover patterns the community has already solved; mitigated by keeping the surface minimal.

### Neutral

- A future migration to LangGraph or similar remains possible: the typed envelope, the `AgentDefinition` schema, and the MCP boundary are stable contracts the runtime can be swapped under.

## Related

- [01 — Agentic System](../software/01-agentic-system.md) — the contract this ADR locks in.
- [ADR 0005 — MCP as the agent-tool boundary](adr-0005-mcp-as-tool-boundary.md) — interacts with this decision.
- [ADR 0003 — SAE for orchestrator runtime](adr-0003-sae-for-orchestrator.md) — where the framework runs.
