# ADR 0004 — Tablestore for the durable ledger

- **Status:** Accepted
- **Date:** 2026-06-10
- **Deciders:** Project leads
- **Consulted:** —
- **Informed:** Implementation team

## Context

The durable ledger holds five tables (`session_records`, `issue_ledger`, `agent_catalog`, `verification_traces`, `message_log`) — see [03 — Shared Memory](../software/03-shared-memory.md). The access pattern is dominantly primary-key reads and writes per session, with periodic analytical reads for the eval harness (see [11 — Eval Harness](../evaluation/11-eval-harness.md)). We need:

- Strong durability.
- Conditional updates to enforce monotonic status transitions on `issue_ledger` rows.
- Idempotent writes keyed by `message_id` for at-least-once bus delivery (see [02 — Communication](../software/02-communication.md)).
- Low ops cost on the hackathon timeline.
- A vector column or a separate vector index for the catalog's semantic-match fallback.

## Decision drivers

| Driver | Weight | Notes |
|---|---|---|
| Operability | high | Low ops cost on the hackathon timeline. |
| Cost | high | Hackathon Alibaba Cloud budget is small. |
| Conditional updates | high | Required for monotonic issue transitions. |
| Eval-time queryability | medium | The eval harness exports snapshots to OSS, so live SQL is not required. |
| Vector column | medium | Catalog semantic-match fallback can also use a separate vector store. |

## Considered options

### Option 1 — Tablestore

**Pros**

- Serverless; minimal ops.
- Conditional puts and updates fit the monotonic-state-transition pattern.
- Throughput is right-sized for hackathon scale (low to moderate).
- Cost is pay-per-use at low volume.

**Cons**

- Schema flexibility is real but ad-hoc SQL is not the strength; eval queries against the ledger are coarser.
- Vector column support, if present, may not match the corpus vector store's choice — `TODO(verify-docs)`.

### Option 2 — ApsaraDB RDS for PostgreSQL with `pgvector`

**Pros**

- Familiar SQL surface for eval-time analytics.
- `pgvector` colocates the catalog semantic-match index.
- Mature ecosystem.

**Cons**

- Instance sizing, backups, and patching add ops overhead.
- Cost floor is non-trivial even at low traffic.
- Schema migrations during hackathon iteration are slower than the equivalent Tablestore change.

### Option 3 — A hybrid (Tablestore for hot writes, RDS for analytics export)

**Pros**

- Each system used to its strength.

**Cons**

- Two systems to operate in a hackathon timeline.
- Duplicate state; sync logic to maintain.

## Decision

**Adopt Option 1 — Tablestore for the durable ledger.** RDS PostgreSQL is the documented fallback if Tablestore conditional update semantics fall short for the monotonic transition pattern.

The eval harness exports per-run snapshots to OSS (see [11](../evaluation/11-eval-harness.md)); ad-hoc queries against the ledger are not required during a run, which removes the SQL-on-live-data argument.

For the catalog semantic-match index, two paths are acceptable:

- A Tablestore vector column if confirmed in the live docs (`TODO(verify-docs)`).
- A separate small vector index colocated with the corpus vector store, keyed by `agent_def_id` — independent of the corpus chunks.

## Consequences

### Positive

- One serverless durable store, low ops.
- Conditional updates enforce the monotonic transitions the lifecycle requires.
- Cost is bounded and observable.

### Negative

- Eval-time analytics are slightly coarser; the harness compensates by exporting to OSS and reading from there.
- `TODO(verify-docs)` items must be closed before code lands: Tablestore conditional update API; vector column support (if used).

### Neutral

- A move to RDS later is mechanical: the ledger schemas are small and the writes are abstracted behind the runtime's ledger client.

## Related

- [03 — Shared Memory](../software/03-shared-memory.md) — the table schemas.
- [08 — Cloud Architecture](../cloud/08-cloud-architecture.md) — the broader service-mapping trade-off.
- [11 — Eval Harness](../evaluation/11-eval-harness.md) — snapshot export pattern.
