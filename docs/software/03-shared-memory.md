# 03 — Shared Memory

> The three memory tiers (working, durable, object), their schemas and access patterns, the consistency model, and the retention policy that satisfies the positioning rule.

Agents in Batas Swarm hold no local state between turns (see [01](01-agentic-system.md)). Every fact they need either arrives in the inbox (see [02](02-communication.md)) or is read from shared memory. This document is the contract for that shared memory: what lives where, what shape it has, how stale it can be, and when it is deleted.

## Three tiers, one model

```mermaid
flowchart LR
    subgraph Working [Working memory — Redis/Tair]
        WM1[session state<br/>blackboard]
        WM2[idempotency set<br/>message_id dedup]
        WM3[budget counters]
    end
    subgraph Durable [Durable ledger — Tablestore or RDS]
        DL1[task ledger<br/>issues + status]
        DL2[agent catalog]
        DL3[session records]
        DL4[verification traces]
        DL5[message log]
    end
    subgraph Object [Object storage — OSS]
        O1[corpus documents]
        O2[corpus chunks + embeddings index manifests]
        O3[per-session artifacts<br/>intake packet, case summary PDF]
        O4[tool run inputs/outputs]
    end
    A[Agent turn] --> WM1
    A --> DL1
    A --> O3
    V[Vector store] -.queries.-> O2
```

Tier choices are dictated by access pattern, not by tidiness:

- **Working memory** is hot, small, ephemeral, and read by every agent turn. It needs single-digit-ms reads, eviction, and TTL.
- **Durable ledger** holds the artifacts a session is judged on: the issue ledger, the verification trace, the session record. It needs durability, transactional writes for ledger transitions, and queryability for evaluation.
- **Object storage** holds anything big or immutable: the corpus itself, embedding index manifests, and per-session blobs. It needs cheap-per-GB and content-addressable reads.

Concrete storage choices and the rationale (Tair vs Redis-on-ECS, Tablestore vs RDS, OSS bucket layout) are in [08 — Cloud Architecture](../cloud/08-cloud-architecture.md). This doc fixes the **logical** model.

## Working memory

### Session blackboard

The session blackboard is a single Redis hash keyed by `session:{session_id}`. It holds the live state every agent needs to see between turns.

```yaml
# Blackboard, hash fields
session_id: 01J...
locale: tl-PH
region: cebu
phase: intake | triage | specialist_work | verification | synthesis | done | failed
topology: bootstrap | steady_state
intake_packet_ref: oss://.../intake.json     # pointer; the blob lives in OSS
issue_ledger_ref: tablestore:issue/01J...    # pointer; rows in durable ledger
budget:
  tokens_used: 12340
  tokens_remaining: 7660
  wall_clock_started_at: 2026-06-10T13:45:00Z
  wall_clock_budget_s: 120
governance:
  spawn_count: 4
  live_agents: 3
  recursion_depth: 1
verification_round_counts:
  claim:01J...: 2
  claim:01K...: 1
dispatcher_id: null | dispatcher#1
```

Read pattern: every agent turn issues one `HGETALL session:{session_id}` (sub-ms). Write pattern: agents publish messages on the bus and the runtime applies a small set of writes back to the blackboard between turns — `HINCRBY`, `HSET`, `HSETNX`. There is no LLM-driven write to the blackboard; the runtime is the writer.

### Idempotency set

For each subscriber, a Redis set `dedup:{subscriber}:{session_id}` holds processed `message_id`s with a TTL matching the session retention window. This is how the at-least-once bus from [02](02-communication.md) becomes effectively once-processed.

### Budget counters

Token and cost counters live in dedicated keys `budget:{session_id}:tokens` and `budget:{session_id}:cost_microcents` so the telemetry hook can `INCRBY` them atomically and the CEO can read them without contending with the blackboard hash.

### Working memory TTLs

| Key family | TTL |
|---|---|
| `session:{session_id}` | session wall-clock budget + 1 hour grace |
| `dedup:{subscriber}:{session_id}` | same as session |
| `budget:{session_id}:*` | same as session |

After TTL the durable ledger is the only record. Working memory is intentionally short-lived because it contains user facts.

## Durable ledger

Five logical tables. Concrete storage and partitioning are decided in [08](../cloud/08-cloud-architecture.md); `TODO(ledger-storage-confirm)`.

### `session_records`

One row per inquiry. The system of record for "this session existed and finished thus."

| Column | Type | Notes |
|---|---|---|
| `session_id` | ULID, PK | |
| `started_at` | timestamp | |
| `finished_at` | timestamp | nullable |
| `phase_final` | enum | `done` / `failed` / `dead_lettered` |
| `locale` | text | |
| `region` | text | nullable |
| `corpus_version` | text | the corpus build id used for this session |
| `model_tier_mapping` | json | resolved `high`/`mid`/`fast` → Qwen model ids at session start |
| `governance_caps_hit` | json[] | which caps tripped, if any |
| `cost_usd_estimate` | numeric | |
| `tokens_total` | int | |
| `user_pii_scrubbed_at` | timestamp | see [retention](#retention) |

### `issue_ledger`

One row per decomposed issue.

| Column | Type | Notes |
|---|---|---|
| `issue_id` | ULID, PK | |
| `session_id` | FK | |
| `topic_tags` | text[] | |
| `assigned_agent_def_id` | text | catalog id, nullable until assigned |
| `assigned_agent_def_version` | int | for replay |
| `status` | enum | `pending` / `assigned` / `in_progress` / `verifying` / `resolved` / `escalated` / `exhausted` |
| `claim_ids` | text[] | claims produced for this issue |
| `unresolved_reason` | text | for the case summary's gaps list |

### `agent_catalog`

The persistent role catalog from [01](01-agentic-system.md).

| Column | Type | Notes |
|---|---|---|
| `agent_def_id` | text, PK | |
| `version` | int, PK | |
| `kind` | enum | |
| `definition_yaml` | text | the full `AgentDefinition` |
| `definition_hash` | text | for dedup |
| `specialty_domain` | text | nullable |
| `specialty_topics` | text[] | |
| `embedding` | vector | for semantic match fallback |
| `source` | enum | `seeded` / `generated` |
| `generated_by_session` | text | nullable |
| `created_at` | timestamp | |
| `status` | enum | `active` / `deprecated` / `quarantined` |
| `usage_count` | int | for the eval harness reuse metric |
| `failure_count` | int | feeds quarantine trigger |

The catalog crosses sessions and is the only durable record that does so by design. User PII never lands here; the Agent Generator sees abstracted topic tags, not facts (see [01](01-agentic-system.md)).

### `verification_traces`

The artifact the demo and the eval harness depend on. One row per claim's full challenge cycle.

| Column | Type | Notes |
|---|---|---|
| `claim_id` | ULID, PK | |
| `correlation_id` | ULID | |
| `session_id` | FK | |
| `issue_id` | FK | |
| `rounds` | json[] | sequence of `{round, kind, finding_or_revision, evidence_refs}` |
| `outcome` | enum | `signed_off` / `dropped_by_arbiter` |
| `final_claim_text` | text | nullable if dropped |
| `final_citations` | json[] | |
| `tone_check_result` | enum | `passed` / `revised` / `failed` |

### `message_log`

A chronological log of every envelope on every topic. Lean — payload bodies above a size threshold are stored as OSS pointers. Used for replay and observability ([10](../cloud/10-observability.md)).

| Column | Type | Notes |
|---|---|---|
| `message_id` | ULID, PK | |
| `session_id` | FK | |
| `topic` | text | |
| `correlation_id` | text | |
| `causation_id` | text | nullable |
| `producer_agent_id` | text | |
| `ts` | timestamp | |
| `payload_ref` | text | inline JSON if small, OSS pointer if large |

### Why a ledger and not "let the bus be the log"

A RocketMQ-class bus has retention but is not the same kind of artifact a Tablestore/RDS query plane is. We need to evaluate sessions ("how many had verifier challenges? what was the average round count?") and replay individual sessions ("show me the trace for `session_id` X"). That is a query workload, not a streaming workload. So the ledger is the system of record for the durable shape of a session; the bus is the system of motion.

## Object storage

The OSS bucket has a fixed prefix layout. **Bucket: `documents`, region: Singapore (`ap-southeast-1`).** Per-environment isolation is by top-level prefix (`dev/`, `eval/`, `demo/`) under the same bucket, with RAM policies scoped by env tag (see [08](../cloud/08-cloud-architecture.md) "Environments").

```
documents/                                  # bucket name
  {env}/                                    # dev | eval | demo
    corpus/
      v{n}/
        raw/{source}/{document_id}.html         # source-fidelity copy
        cleaned/{document_id}.json              # parsed, with provision boundaries
        chunks/{document_id}/{chunk_id}.json    # retrieval units
        embeddings_manifest.json                # what version, what model, what dims
    sessions/
      {yyyy}/{mm}/{dd}/{session_id}/
        intake.json
        case_summary.pdf
        case_summary.json
        answer.{lang}.txt
        artifacts/{misc}.json
    tool_runs/
      {yyyy}/{mm}/{dd}/{tool_run_id}/
        input.json
        output.json
        stdout.log
        stderr.log
```

Two rules:

- **Corpus is content-addressable and immutable per version.** A new corpus version is a new prefix; we never overwrite. The session record stores `corpus_version`, so old sessions remain reproducible. Corpus design is in [07](07-corpus-and-rag.md).
- **Per-session artifacts are namespaced by date** so retention sweeps can operate at prefix level without touching the corpus.

## Vector store

The vector store is a separate logical component (**Tablestore SearchIndex** with KNN vector fields, per [08](../cloud/08-cloud-architecture.md) and [ADR 0007](../decisions/adr-0007-pay-per-use-cost-posture.md)). It indexes corpus chunks with metadata:

| Field | Purpose |
|---|---|
| `corpus_version` | retrieval filters by current version |
| `domain` | enforces specialist `permission_scope.corpus_domains` filter |
| `document_id`, `provision_id`, `chunk_id` | provenance for the Verifier |
| `text_hash` | the Verifier checks the source text the specialist quoted against `text_hash` to detect tampering or hallucinated quotes |
| `embedding` | the vector |

The retrieval contract — what the specialist's `statute.search` returns — is defined in [07](07-corpus-and-rag.md). The point for memory design is that **the vector store is part of the corpus, not the session**: it does not retain per-user state.

## Consistency model

We do not need strict serializability anywhere. We do need three weaker guarantees, each justified.

| Guarantee | Where | Why |
|---|---|---|
| **Read-your-writes on the blackboard, per session** | Working memory | An agent that publishes a message and immediately re-runs must see its own previous write to the blackboard. Redis provides this trivially since we pin a session's reads/writes to one logical key family. |
| **Monotonic issue state transitions** | Durable ledger | `pending → assigned → in_progress → verifying → resolved/escalated/exhausted`, never backwards. Enforced with an `UPDATE ... WHERE status IN (allowed_prior_states)` pattern. |
| **Idempotent ledger writes keyed by `message_id`** | Durable ledger | Because the bus is at-least-once, the runtime may apply the same effect twice. Writes use `INSERT ... ON CONFLICT DO NOTHING` (or Tablestore conditional put on `message_id`). |

What we explicitly do not guarantee:

- Cross-tier transactions. A blackboard write and a ledger write are not atomic. The recovery is replay: the message that triggered both is acknowledged only after both writes succeed; if the second fails, the message redelivers and both writes are re-attempted. Idempotency makes this safe.
- Cross-session ordering. There is no global clock requirement.

## Concurrency: the issue ledger

The ledger row for an issue is the contended object. Two events can race: a Verifier signoff (`verifying → resolved`) and a CEO arbiter decision (`verifying → escalated`). The transition predicate ensures only one wins:

```sql
-- conceptual; see 08 for the actual storage
UPDATE issue_ledger
SET status = $new, ...
WHERE issue_id = $id AND status = $expected_prior
```

The losing turn observes the row already advanced and treats it as a no-op (logged). The losing message is acked. This is the only contended write in the system; everything else is either single-writer per session or content-addressable.

## Retention

The positioning rule treats user facts as sensitive. The retention design distinguishes by content.

| Content | Tier | Retention | Notes |
|---|---|---|---|
| Blackboard, dedup sets, budget counters | Working | session wall-clock budget + 1h grace | TTL'd in Redis. |
| `session_records` (no PII) | Durable | indefinite | Keeps the cost/quality numbers for evaluation. |
| `issue_ledger` (issue topic tags, status, claim ids) | Durable | indefinite | No PII in this table by schema. |
| `verification_traces` (claim text + citations) | Durable | indefinite | Claim text refers to the law, not the user. |
| `message_log` payloads referencing user facts | Durable (header) + OSS (body) | OSS body purged at **T = finished_at + 7 days** | The header row stays so traces are reconstructable; the user-fact body does not. |
| `sessions/.../intake.json`, `answer.*`, `case_summary.*` | OSS | purged at finished_at + 7 days | Deleted by prefix sweep + OSS lifecycle rule. |
| `tool_runs/.../input.json` if it contains user facts | OSS | purged at finished_at + 7 days | Computation inputs (wage, tenure) are user facts. |
| `agent_catalog` | Durable | indefinite | No PII; abstracted topic tags only. |
| Corpus | OSS | versioned forever | Public material. |

At `T`, the runtime runs a sweep that:

1. Sets `session_records.user_pii_scrubbed_at = now()`.
2. Deletes the `sessions/{date}/{session_id}/` OSS prefix.
3. Nullifies `payload_ref` on any `message_log` row whose body lives under that prefix.

The result: traces, counts, and catalog growth survive for evaluation; user facts do not. The window is **7 days** for v1 (decided), tunable per-environment via runtime config if a longer dev-time window is needed for debugging.

## Access control

Memory access is RAM-role gated, defined fully in [09 — Security](../cloud/09-security-isolation.md). The logical rules:

| Component | Working | Durable (read) | Durable (write) | OSS corpus | OSS session | OSS tool_runs |
|---|---|---|---|---|---|---|
| Orchestrator runtime (CEO host) | RW (own session) | R | W (ledger transitions only) | R | RW (own session) | R |
| Intake | RW (own session blackboard) | — | — | — | W (intake.json) | — |
| Specialists | R (own session blackboard) | R (issue row) | — | R (own domain) | — | — |
| Verifier | R (own session) | R | W (verification_traces) | R | — | R |
| Synthesizer | R (own session) | R | — | — | W (answer, case_summary) | — |
| Agent Generator | — | R (catalog) | W (catalog draft) | — | — | — |
| Tool sandbox | — | — | — | R (only if tool declares it) | — | RW (own run id only) |

No agent gets blanket access. The corpus is read-only for everyone except the corpus ingestion job, which is a separate offline component (see [07](07-corpus-and-rag.md)).

## Failure modes

| Failure | Effect | Recovery |
|---|---|---|
| Working-memory node loss mid-session | Session blackboard gone | The session is marked `failed` and the user gets the graceful-failure response with referral. The durable ledger preserves what was completed. Sessions are not auto-replayed in v1. |
| Durable-ledger write timeout | Message ack withheld | Bus redelivers; idempotent write succeeds on retry. |
| OSS write failure for an artifact | Synthesizer cannot finalize | Synthesizer retries with backoff; on persistent failure, session marked `failed`. |
| Catalog corruption (bad generated definition slipped past validation) | Specialist turns fail repeatedly | `failure_count` increments; quarantine triggers; subsequent sessions skip the entry. The session that triggered it falls back to nearest-match or out-of-scope. |
| Retention sweep mid-session | A session whose window starts before sweep runs | Sweep filters `WHERE finished_at IS NOT NULL`; in-flight sessions are never swept. |

## What this layer is and is not

| Is | Is not |
|---|---|
| The contract for state shape, location, TTL, and access. | The choice of concrete services (that is [08](../cloud/08-cloud-architecture.md)). |
| The retention policy that makes the positioning rule operable. | A general-purpose PII policy beyond what this system needs. |
| The substrate for replay and evaluation. | A long-term analytical warehouse. |

## Open questions

- `TODO(ledger-storage-confirm)`: Tablestore vs RDS for the durable ledger — decided in [08](../cloud/08-cloud-architecture.md).
- `TODO(catalog-pii-audit)`: a periodic check that the catalog has not accidentally ingested user facts via a malformed generated prompt.
- `TODO(verification-trace-size)`: trace bodies can grow if a claim cycles many times; cap and overflow-to-OSS rule.
