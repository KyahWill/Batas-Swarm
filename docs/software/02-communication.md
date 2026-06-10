# 02 — Communication

> The pub/sub message bus, topic layout, message envelope and payload schemas, the bootstrap → dispatcher transition, delivery semantics, and sequence diagrams for the critical paths.

This document defines how agents talk to each other. It is intentionally not about transport choice — that lives in [08 — Cloud Architecture](../cloud/08-cloud-architecture.md), which maps the logical bus onto ApsaraMQ for RocketMQ with Simple Message Queue as a lighter alternative. Here we describe the protocol, not the wire.

## Why a bus, not direct calls

Specialists are spawned dynamically, may run in parallel, and may be challenged repeatedly by the Verifier. A direct-call topology would force the CEO to be the single hub for every message, which:

- Bloats the CEO's context window with chatter that does not belong in the issue ledger.
- Couples specialist throughput to CEO turn cadence.
- Makes the steady-state Dispatcher handoff (see [01](01-agentic-system.md)) impossible without restructuring.

A topic-based pub/sub bus solves all three. Agents publish to typed topics; subscribers process messages independently; the CEO only sees the topics it cares about.

## Topic layout

Topics are flat and named. The layout is fixed at deploy time; no agent invents a new topic at runtime.

| Topic | Producers | Subscribers (bootstrap) | Subscribers (steady-state) | Purpose |
|---|---|---|---|---|
| `intake.transcript` | Intake | CEO | CEO | Streamed interview turns and the final structured `IntakePacket`. |
| `triage.issue` | CEO | (none — direct spawn) | Dispatcher | A decomposed issue ready for specialist routing. |
| `specialist.claim` | Specialists | Verifier, CEO | Verifier, CEO | A specialist's proposed claim awaiting verification. |
| `verifier.challenge` | Verifier | the originating specialist, CEO | the originating specialist, CEO | A challenge against a specific claim. |
| `verifier.signoff` | Verifier | CEO, Synthesizer | CEO, Synthesizer | A verified claim, ready to be assembled. |
| `arbiter.request` | Verifier | CEO | CEO | Escalation when `max_verification_rounds` hit. |
| `arbiter.decision` | CEO | originating specialist, Verifier | originating specialist, Verifier | Arbiter rule outcome (drop and flag). |
| `synth.draft` | Synthesizer | Verifier (tone pass), CEO | Verifier (tone pass), CEO | Draft user-facing output for the tone/positioning check. |
| `synth.final` | Synthesizer | API gateway (user surface) | API gateway | The final assembled output. |
| `session.budget` | Telemetry | CEO | CEO | Token/cost/wall-clock budget updates. |
| `session.governance` | Runtime | CEO | CEO | Guardrail trips (cap hit, validation reject, quarantine). |

Two topics are session-scoped via the envelope (see below); we do not create per-session topics, which would multiply infrastructure objects and complicate retention.

### Why these topics and not more granular ones

A topic per `(session, agent_kind)` would be more "tidy" but creates an O(sessions × kinds) topic explosion. The session id in the envelope plus a subscription filter does the same job at constant topic cost. `TODO(transport-filtering)`: confirm the chosen RocketMQ tag/property filtering supports the routing patterns we need.

## Envelope and message schema

Every message on every topic shares an envelope. Payloads vary by topic.

```yaml
# MessageEnvelope v1
message_id: 01J...               # ULID, monotonic
session_id: 01J...               # the inquiry this belongs to
topic: specialist.claim
producer:
  agent_id: labor-specialist#7   # kind + instance ordinal
  agent_def_version: 3           # for replay correctness
correlation_id: 01J...           # links related messages (claim → challenge → signoff)
causation_id: 01J...             # the immediate parent message
ts: 2026-06-10T13:45:22.118Z
trace_id: ...                    # for ARMS tracing, see 10
payload_schema: claim.v1
payload: { ... }                 # topic-specific
```

Three envelope fields do load-bearing work:

- **`session_id`** scopes everything. A subscriber filters by `session_id` to avoid cross-talk. This is the substitute for per-session topics.
- **`correlation_id`** links a claim to its challenges, sign-off, and arbiter decision. The verification trace in [06](06-verification-protocol.md) is reconstructed from messages sharing a `correlation_id`.
- **`causation_id`** gives us the message-level parent pointer. The audit log can render the exact reply chain.

### Payload schemas

The bodies the swarm cares about most. Field omissions below are for brevity; each payload is otherwise self-describing.

```yaml
# intake.transcript / final
payload_schema: intake.v1
intake_packet:
  session_id: ...
  user_locale: tl-PH             # or en-PH, mixed
  user_region: cebu              # nullable; used for referral routing
  facts:                         # canonicalized fact records
    - kind: employment
      tenure_months: 50
      last_monthly_wage: 18000
      currency: PHP
    - kind: dismissal
      date: 2026-05-10
      notice_given: false
      hearing_held: false
  raw_turns: [...]               # for replay / audit
  sufficiency: complete          # complete | gaps:[...]
```

```yaml
# triage.issue
payload_schema: issue.v1
issue:
  issue_id: ...
  session_id: ...
  topic_tags: [labor, illegal_dismissal]
  scope_summary: "Whether dismissal complied with twin-notice and substantive grounds."
  facts_ref: [intake_packet.facts#0, intake_packet.facts#1]   # references, not copies
  assigned_to: null              # filled when spawned
```

```yaml
# specialist.claim
payload_schema: claim.v1
claim:
  claim_id: ...
  issue_id: ...
  kind: legal | computation      # legal-text claim or numeric result
  statement: "Under [Labor Code provision X], dismissal without twin-notice is procedurally infirm."
  citations:                     # required for kind=legal
    - corpus_id: ...
      provenance:
        source: official_gazette
        document_id: ...
        provision: "Art. ___"    # TODO(corpus-verify)
        retrieved_text_hash: ...
  computation:                   # required for kind=computation
    formula_id: separation_pay.v1
    inputs: { tenure_months: 50, last_monthly_wage: 18000 }
    output: { amount: ..., currency: PHP }
    tool_run_id: ...             # links to sandbox run, see 04
  language_register: en
  directive_check: passed        # pre-emitted; verifier re-checks
```

```yaml
# verifier.challenge
payload_schema: challenge.v1
challenge:
  claim_id: ...
  round: 1                       # bounded by max_verification_rounds
  findings:
    - severity: blocker | warning
      kind: citation_missing | citation_mismatch | computation_wrong | directive_language | scope_violation
      detail: "Cited provision text does not contain the quoted phrase."
      evidence:
        - corpus_id: ...
          retrieved_text_hash: ...
  proposed_remedy: revise | drop
```

```yaml
# verifier.signoff
payload_schema: signoff.v1
signoff:
  claim_id: ...
  rounds_taken: 2
  trace_ref: ...                 # pointer to durable trace, see 03
```

```yaml
# arbiter.request / arbiter.decision
payload_schema: arbiter.v1
arbiter:
  claim_id: ...
  reason: max_rounds_reached | loop_detected
  decision: drop_and_flag        # only outcome in v1
  surfaced_to_user_as: unresolved_claim
```

```yaml
# synth.draft / synth.final
payload_schema: synth.v1
synth:
  user_answer: { lang: tl, text: "..." }     # plain-language, user's register
  case_summary: { lang: en, sections: {...} }# structured English, see 13
  referral_block: { region: cebu, channels: [pao, ibp, dole] }
  disclaimer: { variant: default, lang_pair: [tl, en] }
  unresolved_claims: [...]                   # surfaced honestly
```

```yaml
# session.budget
payload_schema: budget.v1
budget:
  tokens_used: 12340
  tokens_remaining: 7660
  wall_clock_remaining_s: 38
  cost_estimate_usd: 0.092
```

```yaml
# session.governance
payload_schema: governance.v1
governance:
  event: cap_hit | validation_rejected | catalog_quarantined
  detail: "max_live_agents_per_session reached"
  action_taken: spawn_blocked
```

`TODO(schema-registry)`: choose how schemas are stored and version-bumped (file-system in repo vs Nacos vs Tablestore table). Bias toward keeping them in the repo for v1 simplicity.

## Delivery semantics

| Property | Choice | Why |
|---|---|---|
| Delivery | at-least-once | Standard for RocketMQ-class buses. Subscribers must be idempotent on `message_id`. |
| Ordering | per `correlation_id` | A claim's challenge must arrive after the claim. We rely on the transport's ordered-by-key guarantee within a single key, not global order. |
| Idempotency | required of every subscriber | Subscribers dedupe on `message_id` via a small Redis set with TTL. |
| Acks | explicit, after the agent turn completes and any memory writes are durable | Crash before durable write → message redelivered, agent re-runs the turn. Safe because turns are pure functions of inputs. |
| Dead-letter | per topic | A message that fails N consecutive turns is dead-lettered and the session is marked `failed`. CEO emits a `synth.final` with a graceful failure message + referral. |

`TODO(transport-confirm)`: confirm the RocketMQ tag/key features used here (per-key ordering, dead-letter routing) against the live Alibaba Cloud docs before we code.

## Bootstrap phase

At session start, the CEO is also the router. Specialists do not subscribe to the bus directly; they receive their issue assignment from the CEO and publish back to topics the CEO is subscribed to.

```mermaid
sequenceDiagram
    participant I as Intake
    participant C as CEO
    participant S1 as Specialist#1
    participant S2 as Specialist#2
    participant V as Verifier

    I->>C: intake.transcript (final)
    C->>C: decompose
    C->>S1: triage.issue (direct spawn)
    C->>S2: triage.issue (direct spawn)
    S1->>V: specialist.claim
    S2->>V: specialist.claim
    V-->>S1: verifier.challenge
    S1->>V: specialist.claim (revised)
    V->>C: verifier.signoff
    V->>C: verifier.signoff
```

Why this phase exists: it removes one component (the Dispatcher) from the demo's critical path on the first inquiry, which simplifies the live demo and the bring-up story. It also gives the CEO a chance to learn (over the first few specialists) where the routing pressure is, before it commits to a Dispatcher.

## Steady-state phase

After the first round of specialists is spawned and the issue ledger is non-trivial, the CEO instantiates a **Dispatcher** and re-subscribes the topology:

- The Dispatcher subscribes to `triage.issue` and routes by specialty.
- Specialists publish `specialist.claim` directly to the topic; the Verifier subscribes.
- The CEO drops its `specialist.claim` subscription and keeps only `verifier.signoff`, `arbiter.request`, `session.budget`, and `session.governance`.

```mermaid
sequenceDiagram
    participant C as CEO
    participant D as Dispatcher
    participant S1 as Specialist
    participant S2 as Specialist
    participant V as Verifier
    participant Y as Synthesizer

    C->>D: spawn (with routing table)
    Note over C,D: CEO unsubscribes from specialist.claim
    C->>D: triage.issue
    D->>S1: route
    D->>S2: route
    S1->>V: specialist.claim
    S2->>V: specialist.claim
    V->>C: verifier.signoff
    V->>C: verifier.signoff
    C->>Y: assemble
    Y->>C: synth.draft
    V-->>Y: tone pass
    Y->>C: synth.final
```

The handoff event is published on `session.governance` and recorded in the durable ledger so observability can render the topology change. The Dispatcher's routing table is a snapshot of the catalog plus the in-flight issue assignments; the Dispatcher does not learn or decide — it is a routing function, implemented as deterministic code rather than a model-backed agent ([ADR 0008](../decisions/adr-0008-dispatcher-as-code.md)).

### Why this is not premature optimization

Even within one inquiry, three or four specialists publishing claims back to the CEO produces enough chatter to bloat its context. The Dispatcher exists because the CEO's prompt is about ledger and budget, not message routing. The steady-state phase is also the basis of the Track 3 "agents communicate without a single hub" story for the demo.

## Sequence: the verification cycle

The interaction the demo video centers on. Detail of the protocol is in [06](06-verification-protocol.md); the message flow is here.

```mermaid
sequenceDiagram
    participant S as Specialist
    participant V as Verifier
    participant C as CEO

    S->>V: specialist.claim (round 1)
    V->>V: re-retrieve, re-compute
    V-->>S: verifier.challenge (citation_mismatch)
    S->>V: specialist.claim (round 2, revised)
    V->>V: re-verify
    V->>C: verifier.signoff (rounds_taken=2)

    Note over S,V: If round exceeds max:
    V->>C: arbiter.request
    C-->>V: arbiter.decision (drop_and_flag)
    C-->>S: arbiter.decision
```

Each message in this chain shares a `correlation_id`. The trace assembled from this chain is the artifact the eval harness in [11](../evaluation/11-eval-harness.md) scores and the demo UI animates.

## Sequence: budget exhaustion

```mermaid
sequenceDiagram
    participant T as Telemetry
    participant C as CEO
    participant S as Specialist (in-flight)
    participant Y as Synthesizer

    T->>C: session.budget (tokens_remaining < threshold)
    C->>C: stop spawning new specialists
    S->>C: verifier.signoff (last in-flight)
    C->>Y: assemble (with gaps list)
    Y->>C: synth.final (unresolved_claims surfaced)
```

The user always gets an answer. The answer states what was unresolved and pushes harder on the referral block. This is the documented degradation pattern for the budget cap from [01](01-agentic-system.md).

## What this layer guarantees, and what it does not

| Guaranteed | Not guaranteed |
|---|---|
| Every message carries `session_id`, `correlation_id`, `causation_id`. | Sub-second latency. |
| Subscribers can be horizontally scaled (idempotency on `message_id`). | Global ordering across topics. |
| Verification traces are reconstructable from `correlation_id`. | Exactly-once delivery (we use at-least-once + dedup). |
| Budget and governance events reach the CEO promptly. | Specialist-to-specialist direct chat — there is none in v1. |

## Open questions

- `TODO(transport-filtering)`: confirm RocketMQ subscription filters support `session_id` and `correlation_id` efficiently.
- `TODO(transport-confirm)`: per-key ordering and dead-letter routing semantics on the chosen transport.
- `TODO(schema-registry)`: where schemas live and how they version.
- `TODO(handoff-trigger)`: precise rule for when the CEO instantiates the Dispatcher (issue count, message rate, or time-based).
- `TODO(dlq-policy)`: what the user sees when a session dead-letters partway through.
