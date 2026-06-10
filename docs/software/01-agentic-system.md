# 01 — Agentic System

> Agent roles, lifecycle, the Agent Definition schema, the catalog and on-the-fly generation pipeline, the CEO control loop, and the governance guardrails that keep the swarm bounded.

This document defines the agent layer of Batas Swarm. It is the contract every other software doc builds on: communication (02) carries messages between the agents defined here, shared memory (03) stores their state, sandboxed tool runs (04) execute the tools they call, and the task lifecycle (05) sequences them.

## Design philosophy

The framework is **thin, first-party, and stateless at the agent level**. Each agent is a pure function from `(definition, inbox, memory snapshot)` to `(outbox, memory writes, tool calls)`. Agents do not hold local state between turns: every fact they need has to come from shared memory or the inbox. This gives us three properties we want:

1. **Horizontal scaling** — any worker can pick up any agent's next turn.
2. **Replayability** — a session can be re-run from the durable ledger for debugging and evaluation.
3. **Auditability** — the verification trace is reconstructable, which the positioning rule requires.

We borrow well-understood concepts (control loop, typed state object, tool-calling contract) but do not adopt a third-party agent framework as a hard dependency. LangGraph-style graph orchestration is noted as a future option in [ADR 0001](../decisions/adr-0001-custom-agent-framework.md); nothing in v1 depends on it.

## The cast of agents

Batas Swarm has six agent **kinds**. Most are singletons per session; specialists are spawned per issue.

| Kind | Cardinality per session | Model tier | Purpose |
|---|---|---|---|
| **Intake Interviewer** | 1 | mid | Multi-turn fact extraction in EN/FIL/Taglish until the matter is legally sufficient. |
| **CEO / Triage** | 1 (bootstrap), then hands routing off | high | Decompose intake into legal issues; consult catalog, spawn specialists, manage budget. |
| **Dispatcher** | 0 or 1 (steady state) | — (deterministic code, no model; [ADR 0008](../decisions/adr-0008-dispatcher-as-code.md)) | Created by the CEO to subscribe to bus topics and route by specialty. See [02 — Communication](02-communication.md). |
| **Specialist** | N (one per issue) | high | Answer one issue grounded in retrieved corpus text. Examples: Labor Specialist, Consumer Specialist. |
| **Citation Verifier** | 1 | high | Adversarially challenge specialist claims via independent re-retrieval and re-computation. |
| **Synthesizer** | 1 | mid | Assemble verified findings into plain-language answer + lawyer-ready case summary + referral block. |

The **Agent Generator** is not an agent — it is a system component (a templated prompt + validator) the CEO invokes when the catalog has no match. It produces a new Specialist Agent Definition. See [Catalog and generation](#catalog-and-generation) below.

### Why these kinds and not more

The set is intentionally small. Track 3's value comes from the **interaction dynamics** (catalog growth, adversarial verification), not from a long roster of decorative roles. Adding a dedicated "Translator" or "Tone Police" agent, for example, would dilute the verification budget for no measured gain. Translation is the Intake Interviewer's and Synthesizer's job; tone enforcement is a Verifier check (see [06 — Verification Protocol](06-verification-protocol.md)) and a template constraint (see [13 — Legal Positioning](../compliance/13-legal-positioning.md)).

## The Agent Definition schema

Every agent in the system is described by a versioned **Agent Definition**. Definitions for the six built-in kinds are seeded at deploy time. Generated specialists are produced by the Agent Generator and registered in the catalog.

```yaml
# AgentDefinition v1
id: labor-specialist           # stable slug, unique within catalog
version: 3                     # incremented when prompt or grants change
kind: specialist               # one of: intake | ceo | dispatcher | specialist | verifier | synthesizer
display_name: "Labor Law Specialist"
specialty:                     # only meaningful for kind=specialist
  domain: labor
  topics: [illegal_dismissal, wages, separation_pay, money_claims, 13th_month]
model_tier: high               # high | mid | fast — resolved to concrete Qwen model at runtime
preamble_blocks:               # non-editable preambles injected into the system prompt
  - positioning_rule           # the information-not-advice instruction, always first
  - citation_discipline        # never claim without retrieval; cite provision text exactly
  - language_register          # specialists answer in EN; intake/synth handle FIL/Taglish
system_prompt: |               # the editable body
  You are a Philippine Labor Law Specialist...
tool_grants:                   # least-privilege; Verifier validates these before registration
  - statute.search
  - statute.fetch
  - compute.separation_pay
  - compute.prescriptive_deadline
permission_scope:
  corpus_domains: [labor]      # specialists are bound to their corpus partition
  max_tool_calls_per_turn: 6
  max_turns_per_issue: 8
  egress: none                 # specialists make no outbound network calls
budget:
  max_input_tokens: 16000
  max_output_tokens: 2000
generation:
  source: seeded               # seeded | generated
  generated_by: null           # session_id if source=generated
  generated_at: null
  parent_definition: null      # for evolutionary tweaks
status: active                 # active | deprecated | quarantined
```

Three properties of this schema are load-bearing:

1. **Preamble blocks are non-editable.** The positioning rule cannot be removed by a generated agent's prompt, because the runtime prepends preamble blocks every turn. This is one of the four enforcement layers in [13 — Legal Positioning](../compliance/13-legal-positioning.md).
2. **Tool grants are explicit.** The runtime refuses any tool call whose name is not in `tool_grants`. A generated specialist that "decides" it needs `email.send` does not get to use it.
3. **Permission scope is enforced outside the prompt.** The corpus retrieval tool reads `permission_scope.corpus_domains` from the calling agent's definition and filters the search index accordingly. A Labor Specialist cannot answer a tax question even if it tries.

`TODO(schema-evolution)`: define how older definition versions are migrated when preamble blocks change.

## Agent lifecycle

An agent's lifecycle is short, structured, and replayable.

```mermaid
stateDiagram-v2
    [*] --> Created: CEO assigns issue<br/>or catalog hit
    Created --> Loaded: Definition + memory<br/>snapshot loaded
    Loaded --> Thinking: Inbox processed
    Thinking --> ToolCalling: Tool grants checked
    ToolCalling --> Thinking: Tool result returned
    Thinking --> Publishing: Claims emitted
    Publishing --> Waiting: Awaiting verifier
    Waiting --> Thinking: Verifier challenge
    Waiting --> Done: Verifier sign-off<br/>or arbiter decision
    Thinking --> Done: max_turns_per_issue hit
    Done --> [*]
```

Notable transitions:

- **Loaded → Thinking**: the runtime injects the preamble blocks, the system prompt, the memory snapshot for the agent's scope, and the inbox. No silent context is added.
- **Thinking → ToolCalling**: a tool call is matched against `tool_grants`; an unknown tool fails the turn and is logged. The call is dispatched to a sandboxed tool run (see [04](04-sandboxed-tool-runs.md)).
- **Publishing → Waiting**: a specialist that emits a legal claim does not consider its work done until the Verifier signs off. The claim is published on the bus and the specialist waits.
- **Done by `max_turns_per_issue`**: a specialist that cannot resolve its issue within budget marks the issue as `incomplete-budget-exhausted`. The Synthesizer surfaces this honestly in the case summary rather than papering over it.

There is no "agent restart" semantics. If a turn fails, the runtime re-loads the same definition and memory snapshot and re-issues the turn; the agent has no notion of "having tried before" except via what is in memory.

## Catalog and generation

The **role catalog** is a durable registry of validated Specialist Agent Definitions. It lives in the durable ledger (see [03 — Shared Memory](03-shared-memory.md)). At deploy time it is seeded with the two domain specialists; over many sessions it grows.

### Catalog-first policy

When the CEO produces an issue, it queries the catalog with the issue's topic tags. The matcher is two-stage:

1. **Tag match** — exact match on `specialty.domain` and overlap on `specialty.topics`.
2. **Semantic match** — fallback embedding similarity against catalog definitions when tags miss.

A match above a configured threshold reuses the existing definition. A miss triggers generation.

### Generation pipeline

```mermaid
flowchart TD
    A[CEO: issue with topic tags] --> B{Catalog match?}
    B -- yes --> R[Reuse definition]
    B -- no --> G[Agent Generator]
    G --> P[Draft AgentDefinition<br/>preambles fixed,<br/>tool grants proposed,<br/>scope proposed]
    P --> V[Validation pass]
    V -->|reject| F[CEO falls back:<br/>nearest specialist or<br/>out-of-scope response]
    V -->|accept| C[Register in catalog]
    C --> R
    R --> S[Spawn specialist instance]
```

The **Agent Generator** is a templated prompt that takes the issue description and the catalog gap and produces a draft `AgentDefinition`. It runs on the high tier because spec quality matters. The Generator does not see user PII; it sees the issue's abstract topic, not the user's facts.

The **validation pass** is the gate. It rejects any draft that:

- Omits or alters a required preamble block.
- Requests a tool not present in the tool registry.
- Requests `permission_scope.egress != none` (specialists never have egress in v1).
- Crosses corpus domains that are not declared in deployment config.
- Exceeds budget caps.
- Duplicates a topic set already covered by an active catalog entry above the reuse threshold (prevents catalog bloat).

A rejection is not a silent failure. The CEO receives a structured rejection reason and chooses between (a) routing the issue to the nearest catalog entry with a noted scope-stretch warning surfaced in the case summary, or (b) returning the out-of-scope response per [13](../compliance/13-legal-positioning.md). The choice is logged.

### Why this is a Track 3 centerpiece

The catalog is the swarm's memory across sessions. Two properties matter for the judging criteria:

- **Self-optimization.** The marginal cost of handling a new topic drops as the catalog matures. The eval harness in [11](../evaluation/11-eval-harness.md) reports catalog size and reuse rate as part of efficiency metrics.
- **Bounded growth.** Validation, deduplication, and a quarantine path (see [Governance](#governance-and-guardrails)) prevent the catalog from becoming a junk drawer of half-working clones. Documented limits matter as much as documented growth.

## The CEO control loop

The CEO is the orchestrator for one inquiry. It does not directly answer the user; it decomposes, dispatches, and budgets.

```mermaid
sequenceDiagram
    participant U as User
    participant I as Intake
    participant C as CEO
    participant K as Catalog
    participant G as Generator
    participant S as Specialist(s)
    participant V as Verifier
    participant Y as Synthesizer

    U->>I: inquiry (EN/FIL/Taglish)
    I->>I: multi-turn interview
    I->>C: structured intake
    C->>C: decompose into issues
    loop per issue
        C->>K: lookup by tags
        alt catalog hit
            K-->>C: definition
        else miss
            C->>G: generate
            G-->>C: definition (validated)
            C->>K: register
        end
        C->>S: spawn + assign issue
    end
    par per specialist
        S->>V: emit claim(s)
        V-->>S: challenge or sign-off
    end
    C->>Y: verified findings + intake
    Y-->>U: plain-language answer<br/>+ case summary + referral
```

### The loop, in prose

The CEO's turn cycle on each tick:

1. **Drain inbox.** Read new messages from specialists (claim signed off, issue exhausted, scope-stretch warning) and from the Verifier (escalation arbitration requests, see [06](06-verification-protocol.md)).
2. **Update issue ledger.** For each open issue, advance state: `assigned → in_progress → verifying → resolved | escalated | exhausted`.
3. **Check budgets.** Per-session token and cost budgets are decremented from telemetry. If a budget threshold is crossed, the CEO degrades gracefully: it stops spawning new specialists, allows in-flight specialists to finish, and instructs the Synthesizer to assemble what is verified plus an explicit gaps list.
4. **Arbitrate escalations.** When the verifier-specialist loop hits `max_verification_rounds` for an issue (see [06](06-verification-protocol.md)), the CEO applies the arbiter rule: drop the disputed claim, mark it as unresolved in the case summary, and continue. The CEO does not invent a tie-breaker.
5. **Decide finalization.** When every issue is `resolved`, `exhausted`, or `escalated`, hand the verified findings to the Synthesizer and stop.

The CEO holds no domain knowledge. It does not opine on labor or consumer law. Its prompt is about orchestration, budget, and escalation; the positioning preamble still applies so that any CEO-emitted user-visible text (rare; mostly status updates if the UI shows them) remains informational.

### Why the CEO is not the bus

In the **bootstrap phase**, the CEO is also the router: specialists publish back to the CEO directly. In the **steady-state phase**, the CEO spawns a Dispatcher (see [02 — Communication](02-communication.md)) and steps out of the routing path. This keeps the CEO's context window focused on issue ledger and budget rather than every specialist's chatter, and is the design's answer to the single-hub bottleneck. The handoff is recorded in shared memory so observability can render it.

## Governance and guardrails

Track 3 explicitly rewards swarms that do not run away. The governance layer is first-class, enforced by the runtime, not by goodwill in prompts.

| Guardrail | Limit (v1 default) | Where enforced |
|---|---|---|
| `max_recursion_depth` | 2 (CEO → Specialist → tool; specialists do not spawn specialists) | CEO before spawn |
| `max_live_agents_per_session` | 8 | CEO before spawn |
| `max_issues_per_session` | 6 | CEO during decomposition |
| `max_verification_rounds_per_claim` | 3 | Verifier loop (see [06](06-verification-protocol.md)) |
| `max_tool_calls_per_turn` | 6 (per agent, from definition) | Tool dispatcher |
| `max_input_tokens` / `max_output_tokens` | per-definition, see schema | Model client |
| `session_token_budget` | configured per environment | Telemetry → CEO |
| `session_wall_clock_budget` | configured per environment | Telemetry → CEO |
| Loop detection in verification | claim hash repeats trigger arbiter | Verifier |
| Catalog quarantine | a generated definition that fails N times in production is marked `status: quarantined` and skipped by the matcher | Catalog writer |

When a guardrail trips, the system **degrades visibly**: the case summary marks the affected issue as `incomplete-budget-exhausted` or `unresolved-after-arbiter` and the Synthesizer surfaces this to the user with the referral block. The system never silently truncates work.

`TODO(default-tuning)`: the defaults above are starting points; the eval harness will tune them.

## Worked example: the demo scenario

Re-using the demo from [00 — Overview](../00-overview.md): a worker in Cebu, dismissed without notice or hearing, asks (in Taglish) about separation pay and timing.

1. **Intake** runs an interview: date of dismissal `2026-05-10`, tenure `4 years 2 months`, position, last monthly wage, no twin-notice given, no hearing held. Output: a structured `IntakePacket`.
2. **CEO** decomposes into two issues:
   - `issue:dismissal-due-process` — tags `{labor, illegal_dismissal}`.
   - `issue:money-claims-prescription` — tags `{labor, money_claims, prescriptive_period}`.
3. **CEO** queries the catalog. Both issues hit the seeded `labor-specialist` (no generation needed in v1; generation would matter for, say, a `seafarer-overseas` sub-specialty in a later session).
4. Two `labor-specialist` instances spawn, each scoped to one issue.
5. Specialist A calls `statute.search` and `statute.fetch` to ground its claim about twin-notice and substantive grounds. Specialist B calls `statute.fetch` plus `compute.prescriptive_deadline` with input `dismissal_date=2026-05-10`.
6. Both specialists publish claims. **Verifier** independently re-retrieves and re-computes. Suppose Specialist B's first computation has the wrong starting date (accrual vs filing). Verifier challenges; Specialist B revises; round two passes.
7. **CEO** sees all issues `resolved`, calls **Synthesizer**.
8. Synthesizer emits the Taglish plain-language answer, the lawyer-ready English case summary, and the referral block (DOLE SEnA, PAO, IBP). The output template prepends and appends the disclaimer.

The catalog did not grow in this session, but the verification challenge produced a preserved trace that the eval harness scores and the demo video shows on screen.

## What is in this layer and what is not

| In this layer | Not in this layer |
|---|---|
| Agent kinds, definitions, lifecycle | Bus mechanics, topic layout — see [02](02-communication.md) |
| Catalog reads/writes (logical) | Storage choice for the catalog — see [03](03-shared-memory.md) |
| Tool grants and permission scope (declarative) | Tool execution, sandbox limits — see [04](04-sandboxed-tool-runs.md) |
| CEO loop, budgets, arbiter rule | Verification dialogue mechanics — see [06](06-verification-protocol.md) |
| Sequencing of one inquiry at a high level | Step-by-step inquiry lifecycle — see [05](05-task-lifecycle.md) |
| Governance limits | Cloud-level isolation, RAM roles — see [09](../cloud/09-security-isolation.md) |

## Open questions

- `TODO(schema-evolution)`: migration policy for definition version bumps that change preamble blocks.
- `TODO(catalog-deduplication)`: precise threshold for "duplicates a topic set" in the validation pass.
- `TODO(default-tuning)`: governance numerics to be revisited after the first eval run.
- `TODO(intake-sufficiency)`: how the Intake Interviewer decides "legally sufficient" — heuristic checklist vs LLM judgement; likely a checklist anchored to the two corpus domains.
