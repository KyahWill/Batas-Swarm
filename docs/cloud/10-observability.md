# 10 — Observability

> End-to-end tracing of one inquiry across agents, MCP servers, sandboxes, and data layers; structured logging with redaction; swarm-health metrics; dashboards and alerts; the live swarm visualization for the demo.

The system has more moving parts than a single-agent chatbot. The observability layer is what makes it debuggable, demonstrable, and evaluable. It is also what makes the eval harness in [11](../evaluation/11-eval-harness.md) meaningful: a comparison of (a) single agent, (b) swarm without Verifier, and (c) full swarm only works if we can measure where time, tokens, and errors went in each configuration.

## Three signals, one join key

```mermaid
flowchart LR
    subgraph Signals
        L[Logs<br/>SLS]
        M[Metrics<br/>CloudMonitor]
        T[Traces<br/>ARMS]
    end
    SID[session_id]
    CID[correlation_id]
    TID[trace_id]
    L -.indexed by.-> SID
    L -.indexed by.-> CID
    L -.indexed by.-> TID
    M -.tagged by.-> SID
    T -.spans carry.-> SID
    T -.spans carry.-> CID
    T -.spans carry.-> TID
```

Every observable event carries `session_id` (always), `correlation_id` (when the event belongs to a message chain), and `trace_id` (when it belongs to a request trace). One inquiry is reconstructable from any of the three:

- `session_id` → the full session, across phases and minutes.
- `correlation_id` → one claim's verification chain.
- `trace_id` → one user request's wall-clock span.

The Verifier's verification trace in `verification_traces` (see [03](../software/03-shared-memory.md)) joins on `correlation_id`; the ARMS span tree joins on `trace_id`; SLS queries pivot on `session_id`. Whichever the operator starts from, the other two are one query away.

## Structured logging

Every process emits structured JSON to SLS. Fields are flat, names are stable, and a small redaction list is applied at the call site.

### Core event fields

| Field | Required | Notes |
|---|---|---|
| `ts` | yes | ISO 8601 with ms. |
| `service` | yes | `orchestrator` / `mcp-retrieval` / `mcp-compute` / `sandbox` / `ingestion` / `retention` / `eval`. |
| `level` | yes | `debug` / `info` / `warn` / `error`. |
| `event` | yes | A small, stable vocabulary. See [Event vocabulary](#event-vocabulary). |
| `session_id` | when applicable | |
| `correlation_id` | when applicable | |
| `causation_id` | when applicable | |
| `trace_id` | yes (when in request path) | |
| `span_id` | yes (when in span) | |
| `agent_id` | when applicable | |
| `agent_def_version` | when applicable | |
| `tool_run_id` | when applicable | |
| `claim_id` | when applicable | |
| `issue_id` | when applicable | |
| `corpus_version` | when applicable | |
| `duration_ms` | when measurable | |
| `status` | when applicable | `ok` / `error` / `timeout` / `denied`. |
| `detail` | optional | terse, structured; long bodies go to OSS not into logs. |

Forbidden in logs: raw user utterances, intake `facts` with monetary or date values, computation inputs that include user-supplied facts. The redactor strips these from `detail` by field name; bodies above a small size threshold are not logged at all — instead the log carries `payload_ref` pointing to the OSS blob, the same pattern as the durable `message_log`.

### Event vocabulary

A stable, small set so dashboards and queries do not chase shifting names.

| `event` | Emitted by | Trigger |
|---|---|---|
| `inquiry_received` | API Gateway → orchestrator | A new inquiry hits `/inquiry`. |
| `session_started` | orchestrator | After `session_record` write. |
| `phase_transition` | orchestrator | Every `blackboard.phase` change. |
| `agent_turn_started` / `agent_turn_completed` | orchestrator | Each agent turn. |
| `model_call` | orchestrator + MCP servers | Qwen Cloud call, with `tier`, `model_id`, `input_tokens`, `output_tokens`, `duration_ms`. |
| `tool_call` / `tool_result` | orchestrator + MCP servers | One pair per MCP call. |
| `sandbox_invoke` | compute MCP | One per sandbox start. |
| `bus_publish` / `bus_consume` | orchestrator | One per envelope. |
| `ledger_write` | orchestrator | Each durable write. |
| `claim_submitted` | orchestrator | Specialist publishes a claim. |
| `claim_challenged` | orchestrator | Verifier emits a challenge. |
| `claim_signed_off` / `claim_dropped` | orchestrator | Verifier sign-off or arbiter decision. |
| `tone_check_result` | orchestrator | Tone pass outcome. |
| `governance_event` | orchestrator | Cap hit, validation reject, quarantine. |
| `budget_event` | orchestrator | Threshold crossing or exhaustion. |
| `out_of_scope_returned` | orchestrator | Out-of-scope payload emitted. |
| `synth_final` | orchestrator | Final output produced. |
| `session_finished` | orchestrator | `phase_final` written. |
| `corpus_published` | ingestion | New corpus version goes live. |
| `retention_swept` | retention | One date-prefix sweep completes. |

The vocabulary is intentionally short; specific debug detail goes in `detail` keys rather than new `event` names.

### Sample log line

```json
{
  "ts": "2026-06-10T13:45:22.118Z",
  "service": "orchestrator",
  "level": "info",
  "event": "claim_challenged",
  "session_id": "01J...",
  "correlation_id": "01J...",
  "trace_id": "...",
  "span_id": "...",
  "agent_id": "verifier#1",
  "agent_def_version": 2,
  "claim_id": "01J...",
  "issue_id": "01J...",
  "duration_ms": 412,
  "status": "ok",
  "detail": {
    "round": 1,
    "findings": [{"severity": "blocker", "kind": "computation_inputs_mismatch"}]
  }
}
```

## Distributed tracing

ARMS spans across all in-cluster services. The span tree for one inquiry:

```
inquiry (root span — API Gateway → orchestrator)
├── session_start
├── intake_phase
│   ├── model_call (intake, mid)
│   └── model_call (intake, mid)
├── triage_phase
│   ├── model_call (ceo, high)
│   ├── catalog_lookup
│   └── ledger_write (issue_ledger)
├── specialist_work_phase
│   ├── agent_turn (labor-specialist#1)
│   │   ├── model_call (specialist, high)
│   │   ├── tool_call (statute.search)
│   │   │   └── mcp_invoke (retrieval)
│   │   │       └── vector_query
│   │   ├── tool_call (compute.separation_pay)
│   │   │   └── mcp_invoke (compute)
│   │   │       └── sandbox_invoke
│   │   └── bus_publish (specialist.claim)
│   └── agent_turn (labor-specialist#2) ...
├── verification_phase
│   ├── agent_turn (verifier, round 1)
│   │   ├── model_call (verifier, high)
│   │   ├── tool_call (statute.fetch)
│   │   └── bus_publish (verifier.challenge)
│   └── agent_turn (verifier, round 2)
│       ├── tool_call (compute.prescriptive_deadline)
│       └── bus_publish (verifier.signoff)
├── synthesis_phase
│   ├── agent_turn (synthesizer)
│   ├── tone_pass
│   └── ledger_write (verification_traces)
└── session_finish
```

Two requirements drive the span model:

- **Every model call is its own span** with `tier`, `model_id`, `input_tokens`, `output_tokens`. The cost-per-inquiry metric in [11](../evaluation/11-eval-harness.md) is summed off these spans.
- **Every MCP call and sandbox invocation is its own span** linked to the agent-turn span that triggered it. The eval harness reuses these spans to attribute time between "thinking" (model) and "doing" (tool/sandbox).

`TODO(verify-docs)`: confirm ARMS trace-context propagation works across SAE → FC and into the FC sandbox functions. If it does not, we propagate `trace_id` and `span_id` manually via the MCP request envelope (see [02](../software/02-communication.md)'s envelope already carries `trace_id`).

## Metrics

CloudMonitor for service-level metrics; SLS-derived metrics for application-level metrics that need free-form aggregation. Two categories.

### Service-level (CloudMonitor)

Standard health: SAE CPU/memory, FC invocation count and error rate, Redis hit rate and memory, Tablestore throughput and throttling, RocketMQ depth and consumer lag, OSS request count and 4xx/5xx.

### Application-level (SLS-derived)

The metrics that tell the swarm story, all tagged at minimum with `service`, `corpus_version`, and (where relevant) the environment.

| Metric | Definition | Why |
|---|---|---|
| `inquiries_total` | count of `inquiry_received` | top-of-funnel. |
| `sessions_done_total` | count of `session_finished` with `phase_final=done` | success rate. |
| `sessions_failed_total` / `sessions_out_of_scope_total` | by `phase_final` | failure shape. |
| `phase_duration_ms` | duration of each phase | latency budget breakdown. |
| `model_tokens_total{tier}` | sum of `input_tokens + output_tokens` from `model_call` | cost driver. |
| `model_call_duration_ms{tier}` | latency per tier | tier-mix health. |
| `tool_call_total{tool}` / `tool_call_error_total{tool, kind}` | usage and failure shape per tool | tool-health view. |
| `sandbox_invoke_duration_ms` / `sandbox_oom_total` / `sandbox_timeout_total` | sandbox load and failure mode | sandbox-pool tuning. |
| `bus_consumer_lag` | RocketMQ lag per consumer group | back-pressure detection. |
| `claims_submitted_total` / `claims_signed_off_total` / `claims_dropped_total` | verification outcomes | the verifier-impact metric. |
| `verification_rounds_per_claim` | histogram | how hard the Verifier is working. |
| `challenge_rate` | `claims_challenged_total / claims_submitted_total` | does the Verifier ever fire? |
| `correction_rate` | claims that change between round 1 and final | quality the Verifier produces. |
| `catalog_size` / `catalog_reuse_rate` / `catalog_quarantined_total` | catalog health | the self-optimization metric. |
| `governance_event_total{kind}` | cap hits, validation rejects | the swarm-bound metric. |
| `budget_event_total{kind}` | budget exhaustion etc. | cost-degradation visibility. |
| `tone_check_failed_total` | tone-pass failures (Synth or specialist) | positioning-rule operational health. |
| `corpus_version_active{version}` | which corpus version sessions pin to | safe roll-forward visibility. |

The eval harness reads many of these too — see [11](../evaluation/11-eval-harness.md).

## Dashboards

Three dashboards, each scoped to one consumer.

### Operator dashboard

What an operator needs at a glance:

- Inquiries / minute and success rate.
- p50/p95 phase latency by phase.
- Token usage by tier, current daily ceiling utilization.
- RocketMQ lag and DLQ depth.
- Error spike per service.
- Cost alerts (account-level).

### Swarm-health dashboard

The unique view, since most off-the-shelf dashboards don't carry these.

- `challenge_rate`, `correction_rate`, `mean_rounds_per_claim`.
- `claims_dropped_total` by `kind` (citation_unresolved, computation_wrong, ...).
- `catalog_size` over time, `catalog_reuse_rate`.
- `governance_event_total` by kind — the recursion-cap, live-agent-cap, validation-reject, quarantine counts.
- `tone_check_failed_total`.

### Eval dashboard (per run)

- Citation accuracy, issue-spotting recall, computation correctness — see [11](../evaluation/11-eval-harness.md).
- Cost per inquiry by configuration (a/b/c).
- Latency CDFs by configuration.

`TODO(dashboard-iac)`: dashboards in IaC, not clicks.

## Alerts

Lean, since this is hackathon scale. Alert names map to a runbook entry.

| Alert | Threshold | Notes |
|---|---|---|
| `daily_token_ceiling_75pct` | 75% of $1.50/day hard ceiling (= $1.125) | Headroom alert; not an incident. |
| `daily_token_ceiling_95pct` | 95% | Page. |
| `qwen_cloud_5xx_rate_high` | error rate over 5 min | Page. |
| `dlq_depth_nonzero` | any | Investigate, not page. |
| `tablestore_throttling` | any | Investigate. |
| `sandbox_timeout_rate_spike` | over baseline by N× | Investigate. |
| `tone_check_failure_rate_spike` | any sustained increase | Investigate — possible specialist regression. |
| `catalog_quarantined_spike` | any in 24h | Investigate — possible bad generation. |
| `retention_sweep_failed` | sweep job errors | Investigate same-day. |

`TODO(alert-channels)`: pin the channels (email, IM webhook) for `dev` / `eval` / `demo` environments separately.

## Demo-time swarm visualization

A judging-criteria asset, not an operations asset. The "live swarm visualization" called out in [12](../compliance/12-hackathon-mapping.md) renders the running state of one demo inquiry to a side panel as it happens. It reads:

- `phase_transition` events for the phase indicator.
- `bus_publish` / `bus_consume` events for the live message ribbon.
- `agent_turn_started` / `agent_turn_completed` for the agent boxes.
- `claim_challenged` / `claim_signed_off` for the verification animation.
- `verification_traces` row for the round-by-round diff.
- `catalog_lookup` and (if applicable) generation events for the "specialist created" callout.

```mermaid
flowchart LR
    subgraph Demo UI
        P[Phase indicator]
        A[Agent boxes<br/>spawned on the fly]
        B[Message ribbon<br/>topic, from, to]
        V[Verification animation<br/>round diff]
        C[Case summary panel]
    end
    SLS[SLS streaming query] --> P
    SLS --> A
    SLS --> B
    SLS --> V
    OSS[(OSS sessions/)] --> C
```

The visualization is a **read-only** consumer of the same SLS stream the operator dashboard reads. It is not a privileged or instrumented path; the demo shows the same data the operator sees. This is the Track 3 "show the dialogue and negotiation" requirement in concrete form.

`TODO(viz-impl)`: the visualization's implementation choice (browser app + SLS query, vs a small relay service) lands in the implementation session.

## Replay and evaluation hooks

Three replay modes the observability layer enables, used by [11](../evaluation/11-eval-harness.md):

| Mode | What it does | What it needs from observability |
|---|---|---|
| Counterfactual replay | Re-run a recorded session with a different configuration (e.g., Verifier off) | The `message_log`, `tool_runs/*/input.json`, the pinned `agent_def_version`s, the pinned `corpus_version`. |
| Frozen-prompt replay | Re-run with the same definitions to detect regressions | Same. |
| Catalog ablation | Re-run with a reduced catalog | The catalog snapshot at session start (logged in `session_record`). |

Replay does not need the live traces; it needs the durable artifacts the traces point at. The trace is the *index* for finding the right session to replay.

## Cost observability

A specific concern given the $40 voucher and a sub-$40 Alibaba Cloud floor.

- Every `model_call` span carries `input_tokens` and `output_tokens`; the cost-per-inquiry metric is computed at query time using the runtime config's price-per-token per tier (so a price change recomputes historical numbers).
- `daily_token_ceiling_*` alerts fire from a CloudMonitor metric backed by Redis `day:{date}:tokens`.
- Account-level cost alerts at low thresholds, separately per environment.

`TODO(cost-alerts-numeric)`: pin the thresholds during implementation against actual Alibaba Cloud pricing for the chosen instance classes; we do not pin them here because pricing is version-sensitive.

## What this layer is and is not

| Is | Is not |
|---|---|
| The signal model — logs, metrics, traces — and the join keys that make them coherent. | An APM strategy beyond the demo's needs. |
| The swarm-specific metrics that make the verifier's contribution and the catalog's growth visible. | An eval harness. The metrics feed the harness, but the harness lives in [11](../evaluation/11-eval-harness.md). |
| The demo visualization plan, as a read-only consumer of the same data the operator sees. | An interactive admin console. |

## Open questions

- `TODO(verify-docs)`: ARMS trace propagation across SAE → FC → sandbox.
- `TODO(dashboard-iac)`: dashboards-as-code.
- `TODO(alert-channels)`: per-environment alert routing.
- `TODO(viz-impl)`: demo visualization implementation choice.
- `TODO(cost-alerts-numeric)`: account-level cost thresholds against current pricing.
- `TODO(redaction-list)` (from [09](09-security-isolation.md)): log redaction field list.
