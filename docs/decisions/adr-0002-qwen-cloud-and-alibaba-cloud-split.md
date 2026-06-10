# ADR 0002 — Qwen Cloud for inference, Alibaba Cloud for everything else

- **Status:** Accepted (locked by hackathon rules and submission requirements)
- **Date:** 2026-06-10
- **Deciders:** Project leads
- **Consulted:** —
- **Informed:** Implementation team

## Context

The hackathon mandates:

1. **Model inference via Qwen Cloud** (https://www.qwencloud.com, https://docs.qwencloud.com), with API keys from https://home.qwencloud.com/api-keys. The voucher program provides limited credit (~$40), so cost discipline is part of the design.
2. **Submission proof of Alibaba Cloud deployment** — the architecture must demonstrate use of Alibaba Cloud services, with at least one code file showing the integration.

The two requirements together imply a split: Qwen Cloud is where models run; Alibaba Cloud is where everything else runs.

## Decision drivers

| Driver | Weight | Notes |
|---|---|---|
| Hackathon compliance | binding | Both requirements must be visible. |
| Cost discipline under $40 voucher | high | No always-on GPU; no large clusters. |
| Latency between orchestration and inference | medium | Cross-cloud calls within the same region are acceptable for the hackathon scale. |
| Operability under hackathon timeline | high | Two cloud accounts is enough; minimize new ones. |
| Replayability | high | Pinned model ids per session record so a replay months later behaves the same way. |

## Considered options

### Option 1 — Qwen Cloud for inference, Alibaba Cloud for everything else (the locked-in split)

**Pros**

- Direct satisfaction of both mandates.
- Cleanly maps: inference to Qwen Cloud; orchestration/sandbox/storage/bus/observability to Alibaba Cloud.
- Smallest possible Alibaba Cloud surface that still demonstrates the deployment proof requirement.

**Cons**

- Cross-cloud HTTPS calls from the orchestrator and (potentially) Compute MCP server to Qwen Cloud — minor latency overhead, accepted for v1.
- Two billing surfaces to track.

### Option 2 — Run Qwen models on Alibaba Cloud GPU instances

**Pros**

- Single cloud; no cross-cloud calls.

**Cons**

- Violates the Qwen-Cloud-for-inference mandate.
- Always-on GPU costs would exhaust the Alibaba Cloud budget on the hackathon scale.
- Adds model-serving operations to the scope.

### Option 3 — Hybrid (Qwen Cloud for some tiers, Alibaba GPU for others)

**Pros**

- Could in principle save tokens at the small tier.

**Cons**

- Same mandate violation as Option 2 for any model not served via Qwen Cloud.
- Doubles the model client surface (two providers, two error models).
- Complicates the pinned `model_tier_mapping` for replay.

## Decision

**Adopt Option 1.** All inference goes to Qwen Cloud. All other components — orchestrator runtime, sandboxed tool runs, MCP servers, pub/sub bus, working memory, durable ledger, object storage, vector store, secrets, observability, networking — run on Alibaba Cloud. The component-to-service mapping is in [08 — Cloud Architecture](../cloud/08-cloud-architecture.md).

Concretely:

- **Qwen Cloud** — high / mid / fast tiers, embedding model, all model inference. Per-session model id pin recorded in `session_record.model_tier_mapping`.
- **Alibaba Cloud** — SAE for the orchestrator, Function Compute for sandboxes and MCP servers, ApsaraMQ for RocketMQ, Tair serverless KV for working memory, Tablestore for the durable ledger and the corpus vector index (see [ADR 0007](adr-0007-pay-per-use-cost-posture.md)), OSS for objects, KMS + Secrets Manager, SLS + CloudMonitor + ARMS, API Gateway, VPC.

## Consequences

### Positive

- Both mandates are visible in the architecture, the deployment, and the demo.
- Costs are bounded: Qwen Cloud governed by per-session and daily token caps from [01](../software/01-agentic-system.md); Alibaba Cloud governed by serverless usage and account-level alerts.
- The architecture is honest about the split: judges can see exactly where each provider is used.

### Negative

- Cross-cloud egress to Qwen Cloud is allowlisted at the orchestrator subnet — small operational rule to maintain.
- Two billing surfaces.
- Concrete model ids per tier are decided and listed in [08 — Cloud Architecture](../cloud/08-cloud-architecture.md) "Model tier mapping". Strings are pinned in runtime config (not in code) so a price-sheet change does not require redeploy.

### Neutral

- A future move to a single-cloud setup, if a Qwen-on-Alibaba option became viable, would not require an application code change beyond the model client — the rest of the architecture is independent of where inference runs.

## Related

- [08 — Cloud Architecture](../cloud/08-cloud-architecture.md) — the component-to-service mapping.
- [09 — Security and Isolation](../cloud/09-security-isolation.md) — egress allowlist enforcement.
- [12 — Hackathon Mapping](../compliance/12-hackathon-mapping.md) — submission proof of deployment requirements.
