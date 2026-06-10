# 08 — Cloud Architecture

> The component-to-Alibaba-Cloud-service mapping, deployment topology, data and control flow, scaling posture, cost posture under the hackathon credit, and the file(s) that demonstrably prove Alibaba Cloud usage for the submission.

This document grounds the logical software layers in concrete Alibaba Cloud services. Where the logical contract is fixed (see [01](../software/01-agentic-system.md) through [07](../software/07-corpus-and-rag.md)), this doc says **what runs where**. Where a choice depends on a service feature we have not confirmed against the live Alibaba Cloud docs, we flag it `TODO(verify-docs)` rather than commit. Pricing and quotas are version-sensitive; we do not pin numbers in this document.

## Inputs that constrain the architecture

| Constraint | Source | Implication |
|---|---|---|
| Qwen Cloud handles model inference exclusively | Locked decision; Qwen Cloud voucher credit | Alibaba Cloud carries no GPU. No inference-on-VM, no model hosting. |
| Hackathon credit is small (~$40) | Voucher program | Reserve right-sized services, no always-on GPU/large clusters, lean on serverless where possible. |
| Submission demands proof of Alibaba Cloud deployment | Submission rules | At least one code file demonstrably uses Alibaba Cloud SDK/API; identify it in the docs. |
| CEO orchestration is long-running and stateful | [01](../software/01-agentic-system.md), [05](../software/05-task-lifecycle.md) | Function Compute is a poor fit for the orchestrator; container-class runtime needed. |
| Sandboxed tool runs are short-lived, per-invocation isolated | [04](../software/04-sandboxed-tool-runs.md) | Function Compute fits well. |
| Catalog must persist across sessions | [01](../software/01-agentic-system.md), [03](../software/03-shared-memory.md) | Durable, queryable store with a vector column or a separate vector index. |
| Pub/sub with per-key ordering and DLQ | [02](../software/02-communication.md) | ApsaraMQ for RocketMQ; SMQ is a fallback if the simpler features suffice. |

## Component-to-service mapping

The table below is the canonical mapping. Items marked `TODO(verify-docs)` are designs where a specific service feature needs to be confirmed against the Alibaba Cloud docs before code lands.

| Logical component | Alibaba Cloud service | Notes |
|---|---|---|
| Model inference (all tiers) | **Qwen Cloud API** | Not an Alibaba Cloud service in this architecture; called over HTTPS from the orchestrator and from MCP servers when they need a model. See [Qwen Cloud client](#qwen-cloud-client). |
| Orchestrator runtime (CEO loop, Intake, Synthesizer, Dispatcher, Agent Generator host) | **Serverless App Engine (SAE)** for v1; **Container Service for Kubernetes (ACK)** as the fallback | Long-lived processes, stateful in-memory per session, horizontal scaling. SAE chosen for less ops overhead; see [ADR 0001](../decisions/adr-0001-custom-agent-framework.md) and [Trade-off: SAE vs ACK vs FC](#trade-off-sae-vs-ack-vs-fc). `TODO(verify-docs)`: SAE health-check, blue/green, and per-process concurrency model. |
| Sandboxed tool runs (predefined `compute.*`, `code.exec_python`) | **Function Compute** | Per-invocation isolation, timeout/memory caps, dedicated least-privilege RAM role per function, no egress. See [09](09-security-isolation.md). |
| MCP servers (retrieval + compute) | **Function Compute** behind API Gateway | Stateless HTTPS handlers. Retrieval server reads OSS + vector store. Compute server provisions sandboxes. |
| API Gateway (user-facing chat endpoint + public MCP) | **API Gateway (classic shared edition)** | TLS termination, request routing, rate limits, key auth for the public MCP. Classic shared edition is pay-per-call; the instance-billed Cloud-native API Gateway is rejected for v1 ([ADR 0007](../decisions/adr-0007-pay-per-use-cost-posture.md)). |
| Pub/sub message bus | **ApsaraMQ for RocketMQ** | Per-key ordering, DLQ. **Simple Message Queue (SMQ)** noted as a lighter alternative for very simple deployments. `TODO(verify-docs)`: tag/property filtering for `session_id` and `correlation_id` subscriptions. |
| Working memory (blackboard, dedup, budget counters) | **Tair serverless KV** | Single-digit-ms reads, TTL, atomic INCR. Serverless KV in Singapore, billed per WCU/RCU + storage ([ADR 0007](../decisions/adr-0007-pay-per-use-cost-posture.md), incl. `TODO(verify-units)`). Dev uses Docker Redis. |
| Durable ledger (`session_records`, `issue_ledger`, `agent_catalog`, `verification_traces`, `message_log`) | **Tablestore** primary; **ApsaraDB RDS (PostgreSQL)** fallback | Tablestore for low-ops, schema-flexible row store with strong primary-key reads. RDS PostgreSQL with `pgvector` is the fallback if we want SQL queryability for evaluation, at higher ops cost. See [Trade-off: Tablestore vs RDS](#trade-off-tablestore-vs-rds). `TODO(verify-docs)`: Tablestore conditional update for monotonic status transitions. |
| Vector store (corpus index) | **Tablestore SearchIndex (KNN vector fields)** | Decided in [ADR 0007](../decisions/adr-0007-pay-per-use-cost-posture.md), superseding the earlier AnalyticDB-PG pick: the corpus is small enough that a dedicated, capacity-billed vector database is not justified; vectors colocate with the ledger store at pay-per-use rates. AnalyticDB for PostgreSQL is the documented fallback if SearchIndex KNN disappoints at corpus build time. `TODO(verify-docs)`: KNN availability and limits in `ap-southeast-1`. |
| Object storage (corpus, per-session artifacts, tool run blobs) | **OSS** | Versioned prefix layout from [03](../software/03-shared-memory.md). Lifecycle rules implement the retention policy. |
| Registry/config (schemas, runtime config, feature flags) | **Repo-resident YAML** for v1; **Nacos** noted as upgrade path | Keep it simple; the schema registry doesn't need its own service yet. |
| Secrets | **KMS** + **Secrets Manager** (or Parameter Store-equivalent) | Qwen Cloud API key, any external integration tokens. No long-lived AccessKeys handed to sandboxes. |
| Logs | **SLS (Log Service)** | All processes log JSON lines; structured queries for ad-hoc and dashboards. |
| Metrics | **CloudMonitor** | Service-level metrics + custom application metrics. |
| Distributed tracing | **ARMS** application monitoring | Spans across SAE → FC → Redis/Tablestore/OSS/Qwen. Retained with a ≤$15/month cost watch ([ADR 0007](../decisions/adr-0007-pay-per-use-cost-posture.md)); SLS `trace_id` reconstruction is the drop-to fallback. |
| Networking | **VPC** + **security groups** + **VSwitches** | Tool subnets have egress denied; orchestrator subnet has egress only to Qwen Cloud and Alibaba services. Internet egress to Qwen Cloud via **pay-by-traffic EIP**, not NAT Gateway ([ADR 0007](../decisions/adr-0007-pay-per-use-cost-posture.md)). |
| IaC | **Terraform** with the Alibaba Cloud provider | Single source of truth for what is deployed. `TODO(iac-skeleton)`: a minimal `terraform/` skeleton lands during implementation, not in this session. |

### Why not Function Compute for the orchestrator

We have one logical orchestrator process per session, and a session can run for tens of seconds with many in-flight messages and tool calls. Function Compute is built for stateless, short-lived handlers; representing a long control loop as a chain of FC invocations would force per-tick durable state writes for things we already keep in Redis, increase cold-start exposure, and complicate the trace. SAE keeps the CEO loop in one process that polls the bus and writes to Redis directly. FC remains the right answer for the sandboxed tools that *are* short-lived and stateless.

### Trade-off: SAE vs ACK vs FC

| Option | For | Against | Verdict |
|---|---|---|---|
| **SAE** | Less ops, autoscaling, blue/green deploys, fits a single-container app. | Less control than ACK; v1 features need to be `TODO(verify-docs)` checked. | **Chosen for v1.** |
| **ACK** | Full Kubernetes control, mature ecosystem. | Ops overhead disproportionate to a hackathon scope; cost overhead on a $40 budget. | Fallback if SAE constraints bite. |
| **FC** | Cheapest at low traffic, no idle cost. | Wrong fit for stateful long-running orchestrator (see above). | Only for sandboxes and MCP handlers. |

### Trade-off: Tablestore vs RDS

| Option | For | Against | Verdict |
|---|---|---|---|
| **Tablestore** | Serverless, low ops, fast primary-key reads, fits our session/issue/claim id patterns. | SQL queryability is limited; ad-hoc analytics for the eval harness is harder. | **Chosen for v1**, with the eval harness reading from snapshots exported to OSS. |
| **RDS PostgreSQL + `pgvector`** | Familiar SQL, ad-hoc analytics, and the vector store could co-locate. | Ops overhead (instance sizing, backups); cost floor not negligible at hackathon scale. | Fallback if Tablestore conditional updates fall short. |

`TODO(ledger-storage-confirm)` from [03](../software/03-shared-memory.md) is resolved here as: Tablestore for v1, RDS as documented fallback.

## Deployment topology

```mermaid
flowchart TB
    subgraph Public [Public]
        U[User]
        XC[External MCP client]
    end
    subgraph APIG [API Gateway]
        UG[/inquiry endpoint/]
        MG[/mcp/retrieval endpoint/]
    end
    subgraph VPC [VPC]
        subgraph Orchestrator subnet
            SAE1[SAE: orchestrator<br/>CEO + Intake + Synthesizer<br/>+ Dispatcher + Agent Generator host]
        end
        subgraph MCP subnet
            FCMR[FC: Retrieval MCP server]
            FCMC[FC: Compute MCP server]
        end
        subgraph Sandbox subnet
            FCSB[FC: sandbox pool<br/>compute.* and code.exec_python]
        end
        subgraph Data
            R[(Redis / Tair)]
            T[(Tablestore)]
            V[(Vector store)]
        end
        subgraph Storage
            OSS[(OSS)]
        end
        MQ[(RocketMQ)]
    end
    subgraph External
        QW[(Qwen Cloud API)]
    end

    U --> UG
    XC --> MG
    UG --> SAE1
    MG --> FCMR
    SAE1 <--> MQ
    SAE1 <--> R
    SAE1 <--> T
    SAE1 --> OSS
    SAE1 -. inference .-> QW
    SAE1 --> FCMC
    SAE1 --> FCMR
    FCMR --> V
    FCMR --> OSS
    FCMC --> FCSB
    FCSB --> OSS
    FCSB -. inference .-> QW
```

Subnets are not for performance; they are for egress policy (see [09](09-security-isolation.md)):

- **Orchestrator subnet:** egress allowed only to Qwen Cloud and to Alibaba Cloud service endpoints (Redis, Tablestore, OSS, RocketMQ, FC, KMS).
- **MCP subnet:** egress allowed only to Alibaba Cloud service endpoints (no Qwen for the retrieval server). The compute MCP server may call Qwen Cloud if a Verifier-tier model needs to be consulted within a tool — but in v1 it does not, so egress to Qwen is also denied here pending need.
- **Sandbox subnet:** egress denied to everything. Tools that need a model do not get one; specialists, not tools, hold the model.

`TODO(verify-docs)`: confirm Function Compute's per-function VPC binding and egress policy controls map cleanly to this subnet layout.

## Data and control flow for one inquiry

```mermaid
sequenceDiagram
    participant U as User
    participant G as API Gateway
    participant O as Orchestrator (SAE)
    participant MQ as RocketMQ
    participant R as Redis
    participant T as Tablestore
    participant OSS as OSS
    participant FCR as Retrieval MCP (FC)
    participant V as Vector store
    participant FCC as Compute MCP (FC)
    participant SB as Sandbox (FC)
    participant Q as Qwen Cloud

    U->>G: POST /inquiry
    G->>O: invoke
    O->>T: session_record (insert)
    O->>R: blackboard (init)
    O->>Q: intake model turn
    Q-->>O: response
    O->>MQ: intake.transcript
    O->>Q: triage decomposition
    O->>T: issue_ledger (insert)
    O->>MQ: triage.issue
    par specialist work
        O->>Q: specialist turn
        O->>FCR: statute.search
        FCR->>V: vector query
        FCR->>OSS: chunk fetch (if needed)
        FCR-->>O: hits + text_hash
        O->>FCC: compute.separation_pay
        FCC->>SB: invoke
        SB-->>FCC: result
        FCC->>OSS: tool_runs/.../output.json
        FCC-->>O: result
        O->>MQ: specialist.claim
    and verifier
        O->>Q: verifier turn
        O->>FCR: re-fetch + hash check
        O->>FCC: re-compute
        O->>MQ: verifier.challenge or signoff
        O->>T: verification_traces (insert)
    end
    O->>Q: synthesizer turn
    O->>OSS: case_summary.pdf + answer.txt
    O->>T: session_record (update finished_at)
    O->>G: synth.final
    G-->>U: stream answer + signed download link
```

One control loop, one orchestrator process per session. Everything else either persists (Redis, Tablestore, OSS), routes (RocketMQ, API Gateway), retrieves (Retrieval MCP), or computes (Compute MCP, Sandbox).

## Model tier mapping (decided)

Decided against the Qwen Cloud pricing sheet (see https://www.qwencloud.com/models). All `model_id` strings are pinned in runtime config (not in code) per [ADR 0002](../decisions/adr-0002-qwen-cloud-and-alibaba-cloud-split.md).

| Tier | `model_id` | Price in / out per M tokens | Used by | Rationale |
|---|---|---|---|---|
| `high` | `qwen3.7-max` | $1.25 / $3.75 | CEO/Triage, Specialists, Citation Verifier | Strongest reasoning at a flat (non-context-variable) price; specialists and the Verifier are the quality-critical path. |
| `mid` | `qwen3.7-plus` | $0.32–0.96 / $1.28–3.84 | Intake Interviewer, Synthesizer | Balanced interview and prose-assembly work; price is context-tier-variable, sized to our typical context windows. |
| `fast` | `qwen-turbo` | $0.05 / $0.20 | Routing, classification chores, summarization helpers | Cheapest flat-price model in the catalog; volume calls where reasoning is not load-bearing. |
| embedding | `text-embedding-v4` (Qwen-Embedding) | $0.07 | Retrieval MCP server (corpus chunks), catalog semantic-match index | Cheap, current generation. |
| rerank (optional) | `qwen3-rerank` | $0.10 | Retrieval MCP server, post-`statute.search` quality pass | Optional pass over the top-k hits before returning to specialists. |

### Cost-optimization swap to keep on the table

If the eval harness shows specialists do not need 3.7-Max's full reasoning, swap **specialists** to `qwq-plus` ($0.80 in / $2.40 out — a dedicated reasoning model at ~64% the cost of 3.7-Max). The Verifier stays on `qwen3.7-max` regardless — adversarial work, and the budget save is not worth the quality risk. The CEO can swap to `qwen-plus` ($0.40–1.20 / $1.20–3.60) if orchestration turns prove cheaper than expected; the orchestration prompt is small and the CEO's output is structured, not prose.

The swap is configurable per-environment via the runtime tier mapping; the eval harness records which mapping a run used.

### Reasoning these picks rule out

- **`qwen3.6-max-preview`** (input $1.30–2.00, output $7.80–12.00) — output price 2–3× `qwen3.7-max` for no comparable quality gain at our task shape.
- **`qwen3-max`** (input $1.20–3.00, output $6.00–15.00) — wider price range and similar high-end cost; if a future eval shows `qwen3.7-max` is unavailable or unstable, this is the next-step fallback.
- **`qwen3.5-flash`** ($0.10 / $0.40) — tempting for mid tier, but the Synthesizer's structured English case summary with citation pass-through quality matters; we leave the option to revisit if eval shows mid tier is overprovisioned.

## Qwen Cloud client

The orchestrator and the MCP servers call Qwen Cloud over HTTPS with the API key from KMS-backed secrets storage. Practical rules:

- **Client lives in one library** shared by orchestrator and MCP servers. It handles tier mapping (`high` / `mid` / `fast` → concrete model id from runtime config), token accounting (writes to Redis `budget:{session_id}:tokens`), retries with backoff on `429` and `5xx`, and circuit breaking on sustained failures.
- **Model id resolution at session start.** A session pins its mapping in `session_record.model_tier_mapping`; subsequent turns use the pinned ids, not whatever the runtime config currently says. This protects replay.
- **Streaming where supported, non-streaming for tool-calling turns.** Intake and Synthesizer benefit from streaming back to the user; specialist and verifier turns are non-streamed because we want the structured output before publishing to the bus.
- **No PII in URL paths or query strings.** Bodies only.

Tier→model mapping is decided ([Model tier mapping](#model-tier-mapping-decided)). Concrete `model_id` strings are pinned in runtime config (not in code) so a price-sheet change does not require redeploy.

## Scaling posture

This is a hackathon submission, not a production service. We size for the demo and a moderate evaluation run.

| Component | v1 sizing | Scale knob |
|---|---|---|
| SAE orchestrator | 1–2 instances, modest CPU/RAM | SAE autoscaling on CPU + custom metric (in-flight sessions). |
| FC retrieval MCP | per-invocation | FC concurrency cap. |
| FC compute MCP | per-invocation | FC concurrency cap. |
| FC sandboxes | per-invocation | Hard timeout (8s) keeps tail latency bounded. |
| Redis | smallest persistent-capable instance | Vertical bump if blackboard contention shows in CloudMonitor. |
| Tablestore | reserved capacity for predictable hackathon load | On-demand if traffic spikes. |
| RocketMQ | single small instance | One topic group; partitions per topic per `TODO(verify-docs)`. |
| Vector search (Tablestore SearchIndex) | pay-per-use | Re-evaluate (AnalyticDB-PG fallback) if corpus grows beyond v1. |
| OSS | pay-per-use | N/A. |
| Qwen Cloud | governed by credit | Per-session and per-day budget caps in runtime config; CEO degrades when hit. |

The eval harness ([11](../evaluation/11-eval-harness.md)) is the largest cost concentration after the demo; we run it once per branch update, not continuously.

## Cost posture under $40 voucher

The voucher applies to Qwen Cloud, not Alibaba Cloud. Alibaba Cloud cost is paid separately, with a hard envelope of **USD 40 for the hackathon window** ([ADR 0007](../decisions/adr-0007-pay-per-use-cost-posture.md), which carries the line-item budget and the SAE CU pricing derivation). We stay inside it with:

- Serverless / pay-per-use everywhere it exists (FC, OSS, Tablestore, RocketMQ serverless, Tair serverless KV, classic API Gateway).
- No idle GPU; no GPU at all.
- SAE at 0.5 vCPU / 1 GiB for the prod orchestrator (~$21–23/month always-on at Singapore CU rates); stop-on-idle as the recovery lever.
- No NAT Gateway — pay-by-traffic EIP for Qwen egress.
- Two environments ([ADR 0007](../decisions/adr-0007-pay-per-use-cost-posture.md) D6): `dev` runs in Docker locally; only `prod` carries always-on cloud cost.

Cost alerts at the account level are the **first deployed artifacts** (resolves `TODO(cost-tracking)`), so overruns surface within hours, not days.

Qwen Cloud cost is governed by the per-session token budget cap from [01](../software/01-agentic-system.md). Three further controls.

### Estimated per-inquiry cost on the decided mapping

| Configuration | Approx in / out tokens | Approx cost |
|---|---|---|
| (a) single agent | 8K in / 1.5K out on `high` | ~$0.016 |
| (b) swarm without Verifier | 50K in / 10K out mixed across tiers | ~$0.08 |
| (c) full swarm | 80K in / 18K out mixed across tiers | **~$0.15** |

These are working estimates derived from the agent-turn budgets in [01](../software/01-agentic-system.md); the eval harness reports actual numbers ([11](../evaluation/11-eval-harness.md)).

### Daily ceiling

A counter in Redis (`day:{date}:cost_microcents`) increments per turn from the model client's reported usage; if it exceeds the ceiling the orchestrator returns the graceful-failure response.

| Threshold | Value | Behavior |
|---|---|---|
| Soft warning | **USD 1.00 / env / day** | Operator paged, no auto-throttle. |
| Hard ceiling | **USD 1.50 / env / day** | Orchestrator declines new inquiries; in-flight sessions complete. |

Derivation: $40 voucher across ~20 expected dev+eval+demo days = $2/day if spread evenly, but expected usage is bursty (eval runs and demo day spike). Sub-allocation:

| Bucket | Share | Approx allocation | Capacity |
|---|---|---|---|
| `dev` daily build/test | 50% | $20 | ~130 full-swarm inquiries |
| `eval` runs | 25% | $10 | ~1 full 30-item eval run + 2–3 smoke runs |
| `demo` + buffer | 25% | $10 | Demo day + recovery from any failed runs |

### Eval-run cost note

Eval set v1 is **30 items** (decided), full 30×3 run ~$8. This allows one early-dev baseline run, one mid-dev regression run, and one pre-submission final run inside the $10 eval sub-allocation. See [11](../evaluation/11-eval-harness.md).

### Tier mapping mutability

The development environment may run `mid` everywhere for cost; `prod` (which hosts both eval runs and the demo) uses the production tier mapping above. The eval harness records the mapping each run used in `session_record.model_tier_mapping`.

## Proof-of-deployment file (submission requirement)

The submission requires linking to at least one code file that demonstrably uses Alibaba Cloud services. The cleanest, smallest such file in our architecture is the **OSS-backed corpus chunk writer** used by the ingestion pipeline (see [07](../software/07-corpus-and-rag.md)), because it:

- imports the Alibaba Cloud OSS SDK explicitly,
- writes to a configured bucket and prefix,
- is short and self-contained,
- runs as part of a documented step (corpus publish), so the judges can see it doing the thing it claims to do.

Secondary candidates (also useful to surface in the README):

- The **RocketMQ producer/consumer** in the orchestrator, demonstrating the pub/sub bus.
- The **Tablestore writer** for the durable ledger, demonstrating persistence.
- The **Function Compute deployment** for the sandbox pool, demonstrating isolated tool execution.

`TODO(proof-file)`: in the implementation session, name the exact path and ensure it is linked from the README's "Proof of Alibaba Cloud deployment" section. We do not invent a path here.

## Environments

Two environments ([ADR 0007](../decisions/adr-0007-pay-per-use-cost-posture.md) D6):

| Env | Purpose | Shape |
|---|---|---|
| `dev` | Local iteration | App, Redis, and Apache RocketMQ in Docker; shared pay-per-use cloud services (Tablestore, OSS) under `dev/` prefixes and table namespaces. Tier mapping `mid` everywhere; FC may be skipped for some tools (in-process handler instead). |
| `prod` | Eval runs **and** the submission demo | Full managed stack (SAE, Tair serverless, ApsaraMQ, Tablestore, OSS, FC, API Gateway). Production tier mapping; cost alerts at lowest thresholds. Eval runs are isolated by bus topic prefix, OSS prefix, and Tablestore namespace — not by a third environment. |

The two share an IaC definition with environment-scoped variables. **Decision: single Alibaba Cloud account with per-environment VPCs and tag-based RAM policies.** RAM policies use environment tags (`env=dev|prod`) as conditions; cross-environment access is denied at the policy layer. The simpler operational model fits the hackathon scale; separate accounts via Resource Directory remain a documented upgrade path post-submission.

## Failure isolation across services

| Failure | Detected by | Effect | Recovery |
|---|---|---|---|
| Qwen Cloud upstream error | client retries exhausted | Orchestrator marks turn failed; CEO degrades the session per [05](../software/05-task-lifecycle.md). | Session ends in degraded `Synthesis` or `Failed`. |
| Redis loss | ping fail | Sessions whose blackboard is gone → `Failed`. | Restart, no auto-replay in v1. |
| Tablestore write timeout | client error | Bus message ack withheld; redelivery retries the write. | Idempotency keyed by `message_id` makes retry safe. |
| OSS write fail | client error | Synthesizer retries; persistent fail → `Failed`. | N/A in v1; manual replay. |
| RocketMQ broker unavailable | producer error | Orchestrator pauses bus-dependent turns; user-facing answer returns the graceful-failure response. | Auto-resume on broker recovery; in-flight sessions may end `Failed`. |
| Vector store unavailable | retrieval MCP error | Specialist claims fail verification (no `text_hash`); arbiter drops them; session degrades. | Auto-recovery on vector store availability. |
| FC sandbox cold-start backlog | latency spike | Per-call timeout (8s) may trip more often. | Concurrency-cap tuning; pre-warmed instances if needed. |

The architecture's bias is: when a dependency fails, **degrade visibly** (the user gets an honest response with the referral block) rather than retry indefinitely.

## What this layer is and is not

| Is | Is not |
|---|---|
| The mapping of logical components to Alibaba Cloud services. | Final selection of every service feature — verifications live as `TODO(verify-docs)`. |
| The topology, subnet layout, and egress policy at the design level. | The Terraform skeleton — that lands in implementation. |
| The cost posture given the $40 Qwen credit and modest Alibaba Cloud spend. | A budget commitment — numbers are version-sensitive. |
| The identification of the proof-of-deployment file class. | The exact path — pinned in implementation. |

## Open questions

- `TODO(verify-docs)`: SAE health-check, blue/green semantics, concurrency model.
- `TODO(verify-docs)`: RocketMQ tag/property filtering for `session_id` / `correlation_id`; DLQ routing; per-key ordering guarantees in chosen edition.
- `TODO(verify-docs)`: Tablestore conditional update API for monotonic status transitions.
- `TODO(verify-docs)`: Function Compute per-function VPC binding and egress controls.
- `TODO(cost-tracking)`: cost alert thresholds at the account level.
- `TODO(iac-skeleton)`: Terraform skeleton authored during implementation.
- `TODO(proof-file)`: the exact path of the Alibaba Cloud proof-of-deployment file.
