# 05 — Task Lifecycle

> The end-to-end flow of one inquiry: how it enters, how it advances through each phase, what transitions are valid, what happens when things fail or run out of budget, and the contract between the system and the user at each step.

This document is the **horizontal** view of the system. Where [01](01-agentic-system.md) describes the agents and [02](02-communication.md) the messages, this doc describes the inquiry — one user's session — from the moment a request hits the front door to the moment the case summary is delivered.

## The phases

```mermaid
stateDiagram-v2
    [*] --> Intake
    Intake --> Triage: intake_packet ready
    Triage --> SpecialistWork: issues spawned
    SpecialistWork --> Verification: claims emitted
    Verification --> SpecialistWork: challenge (round < max)
    Verification --> Synthesis: all claims signed off / dropped
    Synthesis --> Done: synth.final delivered
    Intake --> Failed: dead-letter / abandoned
    Triage --> OutOfScope: no in-scope issues
    OutOfScope --> Done: graceful response delivered
    SpecialistWork --> Synthesis: budget exhausted (degrade)
    Verification --> Synthesis: arbiter drops claim
```

Six steady-state phases — `Intake`, `Triage`, `SpecialistWork`, `Verification`, `Synthesis`, `Done` — and three off-path terminals: `Failed`, `OutOfScope`, and degraded `Synthesis`. Each phase is recorded as `blackboard.phase` in shared memory (see [03](03-shared-memory.md)), so observability and any UI can render it directly.

## End-to-end sequence

```mermaid
sequenceDiagram
    participant U as User
    participant G as API Gateway
    participant I as Intake
    participant C as CEO
    participant K as Catalog
    participant S as Specialist
    participant V as Verifier
    participant Y as Synthesizer

    U->>G: POST /inquiry { utterance, locale, region? }
    G->>I: session_create + first turn
    loop until sufficient
        I-->>U: follow-up question
        U->>I: answer
    end
    I->>C: intake.transcript (final IntakePacket)
    C->>C: decompose into issues
    C->>K: lookup / generate per issue
    par per issue
        C->>S: triage.issue
        loop until resolved / max_turns
            S->>V: specialist.claim
            V-->>S: verifier.challenge (or signoff)
        end
        V->>C: verifier.signoff
    end
    C->>Y: assemble
    Y->>V: synth.draft (tone pass)
    V-->>Y: tone signoff
    Y->>G: synth.final
    G-->>U: plain-language answer + case summary + referral
```

The diagram compresses a lot. The rest of this document walks each phase.

## Phase: Intake

**Entry condition:** a new inquiry hits API Gateway. The runtime creates a session record (durable), allocates a blackboard (working memory), and stamps `corpus_version` and `model_tier_mapping` per [03](03-shared-memory.md).

**Goal:** produce an `IntakePacket` (schema in [02](02-communication.md)) that is *legally sufficient* for triage, or determine that no progress is possible.

**Sufficiency rule.** The Intake Interviewer is checklist-anchored to the two corpus domains. For each candidate domain it has a small required-fact set (labor: matter type, dates, employment basics; consumer: matter type, transaction date, product, defect, attempts to resolve). The interviewer iterates until either the checklist for at least one domain is satisfied, or the user signals they have no more facts, or the wall-clock budget for intake is exhausted. `TODO(intake-sufficiency)` from [01](01-agentic-system.md) pins the checklist.

**Language handling.** The interviewer accepts EN, FIL, and Taglish freely. The output `IntakePacket` is internally canonicalized: facts in structured fields use English keys and ISO dates; `raw_turns` preserves the user's original register for the Synthesizer to mirror tone back. No translation is exposed to the user as a separate step.

**Disclaimer surface.** The persistent disclaimer and the "Consult a lawyer" CTA are present in the UI from the first message (see [13](../compliance/13-legal-positioning.md)). The Intake Interviewer does not "warm the user up" by deferring the disclaimer.

**Exit transitions.**

- `Intake → Triage` when `sufficiency: complete` (or `gaps:[...]` with at least one domain satisfied — gaps are passed to the Synthesizer for the case summary's open-questions section).
- `Intake → Failed` if the user abandons mid-turn beyond a session timeout, or the bus dead-letters on this session. The user gets the graceful-failure response on next visit; no half-finished artifacts are surfaced.

**What the user sees during this phase:** an interactive chat. Each model turn includes a follow-up question or an acknowledgment; the side panel can display "Phase: Intake."

## Phase: Triage

**Entry condition:** an `IntakePacket` is published.

**Goal:** decompose into issues, look up or generate specialists, spawn them.

**Decomposition.** The CEO reads the packet and emits 1–N `triage.issue` payloads with topic tags. The decomposition prompt is constrained: issues must map to topic tags the catalog or the corpus knows about; "I don't know what this is" issues are not allowed at this stage.

**Per-issue routing.** Catalog-first, generate-if-missed, validate-before-register, as described in [01](01-agentic-system.md). The CEO does not start specialists in parallel until all routing decisions are made — this keeps the catalog write race-free for the rare case where two issues in the same session would generate the same new specialist.

**`OutOfScope` terminal.** If decomposition produces zero in-scope issues, triage emits an out-of-scope response per [13](../compliance/13-legal-positioning.md). The Synthesizer is not engaged; the API Gateway returns the structured out-of-scope payload (statement + referral + disclaimer). The session is marked `done` with `phase_final: done`, `out_of_scope: true`.

**Budget gates.** `max_issues_per_session` is enforced here. If decomposition would exceed it, the CEO drops the lowest-priority issues with a logged reason; the dropped issues become `open questions for counsel` in the case summary, not silent omissions.

**Exit transition.** `Triage → SpecialistWork` once every kept issue has an `assigned_agent_def_id` and an instance has been spawned.

## Phase: SpecialistWork

**Entry condition:** specialists exist and have received their `triage.issue`.

**Goal:** for each issue, produce verified claims.

This is where the two centerpiece dynamics — the catalog and the verification challenge loop — do their work, but from the lifecycle perspective the phase is simple: specialists run their turn cycle from [01](01-agentic-system.md), call tools from [04](04-sandboxed-tool-runs.md), and publish claims to the Verifier. The CEO is mostly watching budgets here.

**Parallelism.** Specialists do not coordinate; they run in parallel. Two specialists may incidentally cite the same provision; the Synthesizer is responsible for not duplicating it in the final case summary. Specialists do not consult each other (no specialist-to-specialist topic in v1, per [02](02-communication.md)).

**Per-issue exhaustion.** A specialist that hits `max_turns_per_issue` without producing a sign-off-able claim marks the issue `exhausted` with a reason. The phase does not stall on it.

**Exit transition.** `SpecialistWork → Verification` is conceptual rather than wall-clock — verification interleaves continuously. The phase is "complete" when all issues are in a terminal state (`resolved`, `escalated`, or `exhausted`).

## Phase: Verification

**Entry condition:** a `specialist.claim` is on the bus.

**Goal:** every claim either signs off or is dropped by the arbiter. No unverified claim reaches the Synthesizer.

The mechanics — challenge format, rounds, evidence, arbiter rule — are in [06](06-verification-protocol.md). The lifecycle hooks are:

- `claim:* → signed_off` advances its issue toward `resolved` (the issue is resolved once **all** its claims sign off).
- `claim:* → dropped_by_arbiter` marks the claim as unresolved on its issue. The issue can still be `resolved` if its other claims signed off, with the dropped claim appearing in the case summary's gaps list.
- `verification_round_counts[claim_id]` on the blackboard is incremented every round and read by the loop-detector.

**Exit transition.** Verification continues until every claim is in a terminal state. The phase boundary is logical: the CEO advances to `Synthesis` once `every issue.status ∈ {resolved, escalated, exhausted}` and `every claim.status ∈ {signed_off, dropped_by_arbiter}`.

## Phase: Synthesis

**Entry condition:** all claims are terminal; the CEO has the verified findings ready.

**Goal:** produce `synth.final` — the plain-language answer (in the user's register), the case summary (English, structured), and the referral block.

**Inputs to the Synthesizer.**

| Input | Source |
|---|---|
| `IntakePacket` (with `raw_turns` for register mirroring) | OSS via blackboard `intake_packet_ref` |
| Per-issue resolved claims | Durable ledger `verification_traces` filtered by `outcome: signed_off` |
| Per-issue dropped/exhausted reasons | `issue_ledger`, `verification_traces` |
| Region (for referral targeting) | Blackboard |
| Corpus version | Session record |
| Locale | Blackboard |

**Tone pass.** Before publishing `synth.final`, the Synthesizer publishes `synth.draft`. The Verifier re-checks for directive language and missing template elements (heading disclaimer, referral block, footer disclaimer). A failed tone pass bounces the draft back; the synthesizer revises. This is the same Verifier kind from [06](06-verification-protocol.md), called in a different mode — tone, not citation.

**Template enforcement.** The output template is not produced by the Synthesizer's prompt; it is applied by the runtime after the Synthesizer's content is assembled, so the disclaimer and referral block cannot be omitted regardless of what the Synthesizer emits. This is the third enforcement layer from [13](../compliance/13-legal-positioning.md).

**Case summary structure.** Fixed per [13](../compliance/13-legal-positioning.md): Caption / Material facts / Issues / Applicable law (with quoted provisions and citations) / Indicative computations / Open questions / Disclaimer. The Synthesizer fills sections; the runtime stamps the caption with anonymized parties, the corpus version, and the inquiry date.

**Artifact write.** The case summary is written to `oss://.../sessions/{date}/{session_id}/case_summary.{pdf,json}`; the user-facing answer to `answer.{lang}.txt`. The session record's `finished_at` is set; `phase_final = done`.

**Exit transition.** `Synthesis → Done` after `synth.final` is published and persisted.

## Phase: Done

**Goal:** deliver the result to the user, return a stable identifier, and start the retention clock.

The API Gateway streams the user-facing answer back to the user and surfaces a download link for the case summary (signed URL, scoped to the session, expiring at the retention window — see [03](03-shared-memory.md)).

The session record is committed. The PII retention sweep is scheduled at `finished_at + retention_window`. Catalog `usage_count` increments are applied. Telemetry final-cost rollups land. The bus retains the `synth.final` message until its topic retention expires.

The user has the option to invoke a "Refine my intake" loop from the UI — `TODO(refine-loop)`: out of scope for v1 docs, but flagged here so the lifecycle does not implicitly forbid it.

## Off-path: `Failed`

A session ends in `Failed` if:

- The bus dead-letters a load-bearing message (see [02](02-communication.md)).
- Working memory is lost mid-session (see [03](03-shared-memory.md)).
- The Synthesizer cannot persist artifacts after retries.
- The user explicitly abandons (long inactivity beyond session wall-clock budget).

The user, on their next interaction with that session id, sees a graceful-failure message including the referral block. The durable ledger preserves whatever did complete (issues resolved, traces written) for evaluation and debugging; the corresponding OSS artifacts that were partially written follow the same retention sweep.

## Off-path: `OutOfScope`

Distinct from `Failed`. The system worked correctly; the matter falls outside the labor and consumer corpora. The user gets the out-of-scope payload (statement, referral, disclaimer). No citations, no analysis, no "best guess." Recorded as `phase_final: done, out_of_scope: true` for the eval harness to score (recall on the out-of-scope test set is a metric — see [11](../evaluation/11-eval-harness.md)).

## Degraded `Synthesis`

When the session budget is exhausted mid-`SpecialistWork` or `Verification`, the CEO degrades to `Synthesis` early. The Synthesizer assembles only the verified findings to date; the gaps list contains every issue still in `pending`, `assigned`, `in_progress`, `verifying`, or `exhausted`. The case summary explicitly states what was not done and why. The referral block is the same; if anything, the user-facing answer leans harder on the "consult a lawyer" framing because the system did less work than usual.

## Transition matrix

For implementers, the allowed transitions on `issue.status` and `claim.status`:

```
issue.status:
  pending     → assigned
  assigned    → in_progress | exhausted
  in_progress → verifying    | exhausted
  verifying   → resolved     | escalated | exhausted
  resolved    → (terminal)
  escalated   → (terminal)
  exhausted   → (terminal)

claim.status:
  pending           → in_review
  in_review         → revised   | signed_off | dropped_by_arbiter
  revised           → in_review
  signed_off        → (terminal)
  dropped_by_arbiter→ (terminal)
```

Backwards transitions are forbidden. Idempotent ledger writes (`UPDATE ... WHERE status = expected_prior`) make the matrix safe under at-least-once message delivery (see [03](03-shared-memory.md)).

## Budgets across the lifecycle

| Phase | Dominant cost | Dominant cap |
|---|---|---|
| Intake | LLM turns at mid tier | wall-clock budget for intake (sub-quota) |
| Triage | one high-tier turn + catalog/generator | `max_issues_per_session` |
| SpecialistWork | high-tier turns × issues | `max_live_agents_per_session`, `max_turns_per_issue` |
| Verification | high-tier turns × challenge rounds + tool re-runs | `max_verification_rounds_per_claim` |
| Synthesis | one mid-tier turn + tone pass + render | template rules (non-numeric) |

The CEO watches `session.budget` (see [02](02-communication.md)) and applies graceful degradation. The degradation is **visible**: the case summary says what was skipped.

## Replay and evaluation hooks

Because every phase transition is in the durable ledger and every message is in `message_log` (per [03](03-shared-memory.md)), a session is replayable. The eval harness in [11](../evaluation/11-eval-harness.md) leans on this in three ways:

- **Counterfactual replay.** Re-run a session with `Verifier` disabled to measure the verifier's contribution (the (b) baseline of (a)/(b)/(c)).
- **Frozen-prompt replay.** Re-run with the original `agent_def_version`s to detect regressions when a definition changes.
- **Catalog ablation.** Re-run with the catalog seeded only with v0 specialists to measure the value of generated entries.

The phase model makes these replays well-defined.

## What the lifecycle owes the user

A short list, deliberately short:

1. A response — answer or out-of-scope or graceful-failure — within the wall-clock budget.
2. A case summary attached to any non-failed response.
3. A referral block on every response.
4. A disclaimer on every response.
5. An honest gaps list when the system did less than usual.
6. A reproducible record (corpus version, model tier mapping, trace) of what produced the response.

## Open questions

- `TODO(intake-sufficiency)`: pin the per-domain required-fact checklists.
- `TODO(refine-loop)`: spec for the post-Done "refine my intake" flow.
- `TODO(intake-wall-clock-quota)`: numeric sub-quota for intake within the session wall-clock budget.
- `TODO(failed-state-resume)`: whether a `Failed` session is resumable by the same user via a session token, or always restarts.
- `TODO(answer-streaming)`: whether `synth.final` streams to the user incrementally or is delivered atomically once the tone pass clears.
