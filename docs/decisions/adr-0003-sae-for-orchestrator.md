# ADR 0003 — Serverless App Engine for the orchestrator runtime

- **Status:** Accepted
- **Date:** 2026-06-10
- **Deciders:** Project leads
- **Consulted:** —
- **Informed:** Implementation team

## Context

The CEO loop, Intake, Synthesizer, Dispatcher, and the Agent Generator host together form one long-running, stateful process per session. A session can run for tens of seconds with many in-flight messages and tool calls. The agent-layer contract is in [01 — Agentic System](../software/01-agentic-system.md), and the lifecycle is in [05 — Task Lifecycle](../software/05-task-lifecycle.md).

We need a runtime that:

- Holds a persistent process per orchestrator instance.
- Reads and writes the working-memory blackboard on every tick.
- Polls the message bus continuously.
- Scales horizontally on inquiry volume.
- Costs little when idle (hackathon budget).
- Is operable by a small team on a hackathon timeline.

## Decision drivers

| Driver | Weight | Notes |
|---|---|---|
| Long-running, stateful behavior | high | Function Compute is built for short, stateless handlers; a chain-of-FC-invocations design would force durable writes for everything we already hold in Redis. |
| Operability | high | Hackathon team is small; Kubernetes ops overhead is disproportionate. |
| Cost floor | high | $40 voucher is for Qwen Cloud; Alibaba Cloud budget is separately small. |
| Blue/green or rolling deploys | medium | We will iterate during the hackathon; a broken deploy should not break a live demo. |
| Trace propagation across SAE → FC → sandbox | medium | Must work for [10 — Observability](../cloud/10-observability.md). |

## Considered options

### Option 1 — Function Compute for the orchestrator

**Pros**

- Cheapest at low traffic.
- No idle cost.

**Cons**

- The CEO loop is not a per-request handler; modeling it as a chain of FC invocations would force durable state writes on every tick and increase cold-start exposure.
- The bus polling pattern fits a long-lived consumer, not a per-message FC invoke (which is possible but couples retries and the agent's pure-function model awkwardly).
- Trace assembly across many short invocations is noisier than one long span.

### Option 2 — Container Service for Kubernetes (ACK)

**Pros**

- Full control over the runtime.
- Mature ecosystem.

**Cons**

- Cluster ops overhead disproportionate to a hackathon submission.
- Cost floor is higher than SAE for the modest workload.
- Iteration is slower (Helm charts, image builds, rolling updates) than we can absorb in the timeline.

### Option 3 — Serverless App Engine (SAE)

**Pros**

- Container-class runtime without cluster ops.
- Autoscaling, blue/green, and rolling deploys per the platform.
- Modest cost at low instance counts.
- Suits a single-image orchestrator.

**Cons**

- Less control than ACK if a platform constraint surprises us.
- Some platform features (concurrency model per process, health-check semantics) need confirmation against the live docs.

## Decision

**Adopt Option 3 — Serverless App Engine for the orchestrator.** ACK is the documented fallback if SAE constraints bite during implementation. Function Compute remains the right answer for the sandboxed tools and the MCP servers, which *are* short-lived and stateless.

## Consequences

### Positive

- The orchestrator is one container running the agent runtime, polling the bus, reading/writing the blackboard.
- Hackathon iteration is fast: container build, SAE deploy, observe.
- Cost is bounded and observable.
- Trace propagation is one long span tree per session (see [10](../cloud/10-observability.md)).

### Negative

- SAE features need a `TODO(verify-docs)` pass against the live Alibaba Cloud documentation before code lands — specifically health-check, blue/green, and per-process concurrency model.
- A platform limitation discovered late forces a fallback to ACK with one to two days of work.

### Neutral

- The orchestrator's interface to the rest of the system is via the message bus, Redis, Tablestore, OSS, and KMS. Migrating to ACK or another container runtime would not touch those contracts.

## Related

- [08 — Cloud Architecture](../cloud/08-cloud-architecture.md) — the trade-off summary and topology.
- [10 — Observability](../cloud/10-observability.md) — trace propagation requirements.
- [ADR 0002 — Qwen Cloud + Alibaba Cloud split](adr-0002-qwen-cloud-and-alibaba-cloud-split.md).
