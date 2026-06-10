# ADR 0007 — Pay-per-use cost posture and service selections

- **Status:** Accepted
- **Date:** 2026-06-10
- **Deciders:** Project leads (hackathon submission scope)
- **Consulted:** Alibaba Cloud pricing/billing documentation (SAE billing pages, Tair serverless buy console)
- **Informed:** Implementation team

## Context

The implementation goes production-first from day 1: the orchestrator talks to real managed services in production, with no in-process substitutes outside of tests (in-memory fakes remain for unit tests and the eval harness, per the bus/ledger interface decision).

There are two budget envelopes:

- **Qwen Cloud inference:** the ~$40 hackathon voucher, governed by the per-session and daily ceilings in [08 — Cloud Architecture](../cloud/08-cloud-architecture.md).
- **Alibaba Cloud infrastructure:** paid out of pocket. Ceiling for the hackathon window: **USD 40** (raised from an initial $20 willingness).

[08 — Cloud Architecture](../cloud/08-cloud-architecture.md) left several service picks where the default or previously "decided" choice is **instance-billed**. At hackathon traffic volumes, instance-billed services dominate cost while pay-per-use services round to a few dollars. This ADR locks the pay-per-use variants, the environment layout, and the cost guardrail ordering. Where it conflicts with earlier "decided" notes (specifically the AnalyticDB for PostgreSQL vector store), this ADR supersedes them.

All regional pricing below is for **Singapore (`ap-southeast-1`)**, the deployment region.

## Decision drivers

| Driver | Weight | Notes |
|---|---|---|
| $40 Alibaba-side ceiling | high | Instance-billed services ($30–100+/month each) blow the envelope on their own. |
| Production parity from day 1 | high | Prod uses the real managed services; cost control cannot come from stubbing them out. |
| Local dev feedback loop | medium | Dev iteration should not require live-cloud round trips for every run. |
| Ops surface | medium | Fewer distinct services to provision, secure, and monitor. |

## Decisions

### D1 — Vector search moves to Tablestore SearchIndex (supersedes AnalyticDB-PG)

The corpus vector index lives in a **Tablestore SearchIndex with KNN vector fields** on the corpus chunk table, not in AnalyticDB for PostgreSQL.

- The corpus is small (two legal domains; thousands of chunks, not millions). A dedicated vector database is not justified at this scale.
- AnalyticDB-PG is instance/capacity-billed with a floor in the $100+/month class — the single largest threat to the budget envelope.
- Tablestore is already the durable ledger ([ADR 0004](adr-0004-tablestore-for-durable-ledger.md)); colocating vectors consolidates a service and stays pay-per-use.
- The vector metadata contract in [03 — Shared Memory](../software/03-shared-memory.md) (`corpus_version`, `domain`, `text_hash`, provenance fields) is unchanged; only the backing engine changes.
- **Fallback:** AnalyticDB for PostgreSQL remains the documented fallback if SearchIndex KNN quality or latency disappoints at corpus build time.
- `TODO(verify-docs)`: confirm SearchIndex KNN vector query availability and limits in `ap-southeast-1` before corpus ingestion code lands.

### D2 — Working memory on Tair serverless KV

The blackboard, dedup sets, and budget counters use **Tair serverless KV**, not an instance-billed Redis/Tair instance (smallest instances run ~$10–25/month always-on, doubled across environments).

Quoted from the Singapore buy console (pay-as-you-go list prices): **WCU $0.063, RCU $0.03, storage $0.00035**. `TODO(verify-units)`: confirm the unit basis (per capacity-unit-hour vs per 10K requests) before IaC pins capacity; at our op volumes either basis lands in the ~$1–3/month range.

Dev uses Docker Redis (protocol-compatible); only prod touches Tair.

### D3 — Outbound internet via pay-by-traffic EIP, not NAT Gateway

SAE has no internet egress by default. The orchestrator reaches Qwen Cloud through a **pay-by-traffic EIP**. NAT Gateway is rejected: ~$30+/month fixed cost for the same packets at our volume.

### D4 — API Gateway classic shared edition

The user-facing endpoint and public MCP route through the **classic shared API Gateway** (pay-per-call). The newer Cloud-native API Gateway is instance-hour billed (~$70+/month always-on) and is rejected for v1.

### D5 — ARMS retained, with a cost watch item

ARMS distributed tracing stays in the v1 stack (single small serverless app; expectation **≤ $15/month**). SLS remains the system of record: every envelope carries `trace_id`, so traces are reconstructable from structured logs alone. If ARMS billing exceeds the watch threshold, it is dropped and SLS `trace_id` reconstruction becomes the only tracing path — no code change required.

### D6 — Two cloud environments: `dev` and `prod`

Replaces the three-environment layout (`dev` / `eval` / `demo`) in [08](../cloud/08-cloud-architecture.md):

| Env | Runs where | Notes |
|---|---|---|
| `dev` | Docker locally: app, Redis, Apache RocketMQ. Shared pay-per-use cloud services (Tablestore, OSS) under `dev/` prefixes and table namespaces. | No SAE app, no Tair, no cloud bus cost. Tier mapping `mid` everywhere. |
| `prod` | Full managed stack: SAE, Tair serverless, ApsaraMQ, Tablestore, OSS, FC, API Gateway. | Hosts **both** eval runs and the demo. Eval isolation via topic prefix, OSS prefix, and table namespace — not a separate environment. Production tier mapping. |

### D7 — Cost guardrails deploy first

Account-level billing alerts and the daily-ceiling counters from [08](../cloud/08-cloud-architecture.md) are the **first deployed artifacts**, before any swarm code. This resolves the direction of `TODO(cost-tracking)`. At a $40 envelope, overruns must be visible within hours.

## SAE pricing (verified 2026-06-10)

SAE bills on a **CU (compute unit) model**, pay-as-you-go, per the [SAE billing rules](https://www.alibabacloud.com/help/en/sae/latest/sae-billing) and [usage-based billing](https://www.alibabacloud.com/help/en/sae/product-overview/pay-as-you-go) pages — there is no per-instance price list, which is why it is hard to find:

- Standard edition coefficients: **1 CU per vCPU·second**, **0.25 CU per GiB·second** (disk 0.015 CU/GiB·s; 20 GiB temporary disk free per instance).
- Singapore CU price: **~$0.00001069–0.00001176 per CU**.

Derived estimates:

| Spec | CU/s | Per day | Per month (always-on) |
|---|---|---|---|
| 0.5 vCPU / 1 GiB | 0.75 | ~$0.69–0.76 | **~$21–23** |
| 1 vCPU / 2 GiB | 1.5 | ~$1.39–1.52 | ~$42–46 (out of envelope) |

Prod runs at **0.5 vCPU / 1 GiB** until load proves otherwise. The dev app runs in Docker, not SAE (D6). Lever if the envelope tightens: stop the prod SAE app on idle days — CU billing stops with the app; ~6 active hours/day cuts the SAE line to ~$6/month.

## Estimated Alibaba-side budget (hackathon window, ~1 month)

| Line | Est. / month |
|---|---|
| SAE prod orchestrator (0.5 vCPU / 1 GiB, always-on) | $21–23 |
| ApsaraMQ for RocketMQ (serverless) | $1–2 |
| Tablestore (ledger + SearchIndex incl. vectors) | $1–2 |
| Tair serverless KV | $1–3 |
| Function Compute (tools + MCP) | $0–2 |
| OSS | <$1 |
| API Gateway (classic, per-call) | <$1 |
| SLS | $1–3 |
| KMS / Secrets Manager | $1–2 |
| EIP (pay-by-traffic) | $1–2 |
| ARMS (watch item, D5) | ≤$15 expectation |
| **Total** | **~$30–40** (≈$28–38 + ARMS actuals; stop-on-idle lever recovers ~$15 if needed) |

For contrast, the naive deployment of the previous mapping (AnalyticDB-PG, NAT Gateway, instance Redis ×2, always-on dev SAE) estimates at **$150–250/month**.

## Consequences

### Positive

- The full production wiring fits the $40 envelope with headroom levers.
- Two service consolidations: vectors into Tablestore, no NAT appliance.
- Dev keeps a fast local loop with protocol-parity containers (Redis, Apache RocketMQ).

### Negative

- Tablestore KNN in `ap-southeast-1` is unverified (`TODO(verify-docs)`); the ADB-PG fallback reopens the budget question if triggered.
- Tair serverless unit basis unconfirmed (`TODO(verify-units)`).
- Dev-vs-prod bus differs (Apache RocketMQ in Docker vs ApsaraMQ) — subtle feature differences (tag filtering, DLQ behavior) must be covered by the transport spike's test cases running against **both**.

### Neutral

- The `eval` environment becomes a namespace within `prod` rather than a third deployment.

## Related

- [08 — Cloud Architecture](../cloud/08-cloud-architecture.md) — the mapping this ADR amends.
- [ADR 0002](adr-0002-qwen-cloud-and-alibaba-cloud-split.md) — the Qwen/Alibaba split this ADR budgets within.
- [ADR 0004](adr-0004-tablestore-for-durable-ledger.md) — Tablestore choice this ADR extends to vectors.
- [03 — Shared Memory](../software/03-shared-memory.md) — vector store contract (unchanged fields, new engine).
