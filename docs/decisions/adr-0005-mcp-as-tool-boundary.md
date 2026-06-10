# ADR 0005 — MCP as the boundary between agents and tools

- **Status:** Accepted
- **Date:** 2026-06-10
- **Deciders:** Project leads
- **Consulted:** —
- **Informed:** Implementation team

## Context

The system's tools (statute retrieval, statute fetch, citation lookup, monetary computations, deadline math) need a transport between agents and the sandboxed functions that execute them. Track 3's Innovation criterion explicitly names "custom skills, MCP integrations." We also want Qwen Cloud Skills as a complementary distribution channel. Full tool surface is in [04 — Sandboxed Tool Runs](../software/04-sandboxed-tool-runs.md).

Three approaches were considered:

- **In-process tool dispatch** — agents and tools share a runtime; tool calls are local.
- **A bespoke internal RPC** — typed JSON over HTTPS, hand-rolled schema.
- **MCP (Model Context Protocol)** — the open protocol for exposing tools to LLM-driven agents.

## Decision drivers

| Driver | Weight | Notes |
|---|---|---|
| Innovation criterion | high | The hackathon names MCP explicitly. |
| Isolation | high | Tools run in Function Compute sandboxes, not in-process; a transport is required. |
| External reuse | medium | The retrieval surface (Philippine labor/consumer corpus + verification provenance) has value beyond this submission. Exposing it externally with a standard protocol enlarges the contribution. |
| Internal simplicity | medium | We do not want two protocols (one internal, one external). |
| Future portability | low | An MCP boundary makes it easier for other MCP-capable clients to consume the same tools. |

## Considered options

### Option 1 — In-process tool dispatch

**Pros**

- Lowest overhead per call.
- Simple to wire.

**Cons**

- Conflicts with the sandbox isolation model: tools run in FC, not in the orchestrator process.
- Misses the Innovation-criterion credit for MCP.
- Cannot be exposed externally without an additional layer.

### Option 2 — Bespoke internal RPC

**Pros**

- Tailored to our exact needs.
- No external surface unless we add one.

**Cons**

- Reinvents what MCP already specifies.
- Two protocols later if we ever want external reuse.
- Misses Innovation credit.

### Option 3 — MCP

**Pros**

- Native fit for agent-tool communication; SDKs and patterns exist.
- Same protocol serves internal agents and external consumers — no second surface.
- Hackathon-aligned (Innovation criterion).
- Pairs well with the Function Compute hosting model: stateless MCP servers per tool surface.

**Cons**

- We carry the dependency on a spec that is evolving; `TODO(mcp-version)` to pin the version we target.
- External exposure invites rate-limit and auth concerns we would not otherwise face; mitigated by API Gateway key auth and per-key rate limits.

## Decision

**Adopt Option 3 — MCP as the boundary between agents and tools.** Two MCP servers:

- **Retrieval MCP server** — public, hosting `statute.search`, `statute.fetch`, `citation.lookup`. Read-only against the immutable corpus.
- **Compute MCP server** — internal, hosting `compute.*` and `code.exec_python`. Internal-only because `code.exec_python` must not be exposed.

The closed-form `compute.*` tools are *additionally* wrapped as **Qwen Cloud Skills** where the platform supports it (`TODO(skills-verification)`), so the same handler is available via two distribution channels without code duplication. `code.exec_python` is not a skill — internal-only — and the retrieval server is, in v1, not packaged as a skill (the corpus is part of our deployment and not embeddable in a skill artifact in v1).

## Consequences

### Positive

- One protocol from agent to tool, internal and external.
- Innovation criterion earned at the design level, with concrete artifacts (two MCP servers, exposed contracts).
- The retrieval surface becomes a reusable artifact for any MCP-capable client, which strengthens the Problem Value framing (access-to-justice tooling beyond this submission).
- Sandbox isolation is preserved: the MCP server is the dispatch point, the sandbox executes.

### Negative

- Public retrieval surface needs rate limits and API-key auth at API Gateway — operational overhead, manageable.
- Tracking MCP spec evolution is a small ongoing cost.

### Neutral

- A future move away from MCP would require swapping the transport layer but not the tool registry, tool schemas, or sandbox model — those are independent contracts.

## Related

- [04 — Sandboxed Tool Runs](../software/04-sandboxed-tool-runs.md) — the tool registry, the MCP server design, the sandbox model.
- [09 — Security and Isolation](../cloud/09-security-isolation.md) — RAM roles and egress policies for MCP servers.
- [12 — Hackathon Mapping](../compliance/12-hackathon-mapping.md) — Innovation-criterion alignment.
