# Batas Swarm — Documentation

A Philippine legal-information multi-agent system. Submission target: **Track 3 — Agent Society**, Global AI Hackathon Series with Qwen Cloud.

This directory holds the full design documentation. No application code is in scope yet; the design is locked first, the implementation follows.

> **Positioning rule (binding):** the system provides legal information and case preparation, never legal advice. Every output ends with a disclaimer and a referral path. See [`compliance/13-legal-positioning.md`](compliance/13-legal-positioning.md).

## How to read this tree

If you have ten minutes, read in this order:

1. [`00-overview.md`](00-overview.md) — what the system is, the access-to-justice problem, the demo scenario.
2. [`compliance/13-legal-positioning.md`](compliance/13-legal-positioning.md) — the rule that constrains everything else.
3. [`software/01-agentic-system.md`](software/01-agentic-system.md) — the six agent kinds, the catalog, the CEO loop.
4. [`software/06-verification-protocol.md`](software/06-verification-protocol.md) — the adversarial verification dialogue. This is the Track 3 centerpiece.
5. [`evaluation/11-eval-harness.md`](evaluation/11-eval-harness.md) — how we prove the swarm beats a single-agent baseline.

If you have an hour, read everything in numerical order.

## Full tree

### Foundation

| Doc | Purpose |
|---|---|
| [`00-overview.md`](00-overview.md) | Vision, access-to-justice framing, demo scenario, glossary, reading order. |
| [`compliance/13-legal-positioning.md`](compliance/13-legal-positioning.md) | The information-not-advice rule, enforcement at four layers, UPL risk register. |

### Software architecture

| Doc | Purpose |
|---|---|
| [`software/01-agentic-system.md`](software/01-agentic-system.md) | Agent kinds, `AgentDefinition` schema, catalog + generator, CEO loop, governance limits. |
| [`software/02-communication.md`](software/02-communication.md) | Pub/sub topic layout, envelope, payload schemas, bootstrap → dispatcher transition. |
| [`software/03-shared-memory.md`](software/03-shared-memory.md) | Working / durable / object tiers, schemas, consistency, retention. |
| [`software/04-sandboxed-tool-runs.md`](software/04-sandboxed-tool-runs.md) | Tool registry, MCP server design, predefined vs arbitrary code, isolation. |
| [`software/05-task-lifecycle.md`](software/05-task-lifecycle.md) | End-to-end inquiry flow, phases, transitions, degradation. |
| [`software/06-verification-protocol.md`](software/06-verification-protocol.md) | Claim schemas, challenge loop, finding kinds, arbiter, traces. |
| [`software/07-corpus-and-rag.md`](software/07-corpus-and-rag.md) | Sources, versioning, ingestion, chunking, retrieval contract, provenance. |

### Cloud architecture

| Doc | Purpose |
|---|---|
| [`cloud/08-cloud-architecture.md`](cloud/08-cloud-architecture.md) | Component-to-Alibaba-Cloud-service mapping, topology, cost posture. |
| [`cloud/09-security-isolation.md`](cloud/09-security-isolation.md) | RAM roles, VPC, sandbox guardrails, secrets, egress policy. |
| [`cloud/10-observability.md`](cloud/10-observability.md) | Logs, metrics, traces; swarm-health dashboards; demo visualization. |

### Evaluation and compliance

| Doc | Purpose |
|---|---|
| [`evaluation/11-eval-harness.md`](evaluation/11-eval-harness.md) | Three configurations, eval set, metrics, scoring rubric, reporting plan. |
| [`compliance/12-hackathon-mapping.md`](compliance/12-hackathon-mapping.md) | Track 3 fit, submission checklist, judging-criteria alignment, demo video outline. |

### Decisions (ADRs)

| ADR | Subject |
|---|---|
| [`decisions/adr-0001-custom-agent-framework.md`](decisions/adr-0001-custom-agent-framework.md) | Custom thin first-party framework over LangGraph or Qwen-native. |
| [`decisions/adr-0002-qwen-cloud-and-alibaba-cloud-split.md`](decisions/adr-0002-qwen-cloud-and-alibaba-cloud-split.md) | Qwen Cloud for inference, Alibaba Cloud for everything else. |
| [`decisions/adr-0003-sae-for-orchestrator.md`](decisions/adr-0003-sae-for-orchestrator.md) | Serverless App Engine over FC and ACK for the orchestrator runtime. |
| [`decisions/adr-0004-tablestore-for-durable-ledger.md`](decisions/adr-0004-tablestore-for-durable-ledger.md) | Tablestore over RDS PostgreSQL for the durable ledger. |
| [`decisions/adr-0005-mcp-as-tool-boundary.md`](decisions/adr-0005-mcp-as-tool-boundary.md) | MCP as the agent-tool transport, internal and external. |
| [`decisions/adr-0006-drop-and-flag-arbiter-rule.md`](decisions/adr-0006-drop-and-flag-arbiter-rule.md) | CEO-as-arbiter with deterministic drop-and-flag on dispute. |
| [`decisions/adr-0007-pay-per-use-cost-posture.md`](decisions/adr-0007-pay-per-use-cost-posture.md) | Pay-per-use service selections (Tablestore vectors, Tair serverless, EIP, classic API Gateway), two environments, $40 Alibaba-side budget envelope. |
| [`decisions/adr-0008-dispatcher-as-code.md`](decisions/adr-0008-dispatcher-as-code.md) | Dispatcher as deterministic routing code, not a model-backed agent. |

## Two centerpiece dynamics

The design has two interaction dynamics that anchor the Track 3 "Agent Society" framing.

### Self-optimizing role catalog

The CEO triages each inquiry into legal issues. For each issue, it consults a persistent role catalog. If a specialist matches, it reuses; if not, the Agent Generator synthesizes a new Specialist Agent Definition, validates it against governance rules, and registers it for future sessions. The catalog grows over time and the marginal cost of handling a new topic drops. See [`software/01-agentic-system.md`](software/01-agentic-system.md).

### Adversarial citation verification

Every legal claim a specialist makes is held until the Citation Verifier signs off. The Verifier independently re-retrieves the cited provision from the corpus, checks the quoted text against a content hash, and re-runs computations. Disagreements trigger a bounded challenge-and-revise loop; deadlocks resolve to "drop the claim and surface the gap honestly." Resolution traces are preserved and rendered in the demo. See [`software/06-verification-protocol.md`](software/06-verification-protocol.md).

## Conventions

- Architecture docs include at least one Mermaid diagram (rendered inline in Markdown).
- Significant decisions are captured as ADRs in [`decisions/`](decisions/) using the full MADR template.
- Open questions and unconfirmed claims are marked inline as `TODO(...)`. Pricing, model ids, and Alibaba Cloud service feature claims are flagged rather than invented.
- Philippine statute names and RA numbers throughout the docs are placeholders, marked `TODO(corpus-verify)` — pinned during corpus ingestion, not invented here.
- Diagrams are in source form (Mermaid) and rendered to PNG/SVG during the implementation session for the README and submission artifacts.

## Status

Design documentation: **complete**.

- 13 design docs across foundation / software / cloud / evaluation / compliance.
- 8 ADRs covering the locked decisions.
- Locked-in answers: MIT license; pursue LawPhil and SC E-Library terms in parallel with implementation; Tablestore SearchIndex vector store (ADR 0007, superseding AnalyticDB-PG); two cloud environments (`dev`/`prod`) under a $40 Alibaba-side budget envelope (ADR 0007); Dispatcher as deterministic routing code (ADR 0008); 7-day session retention; recommended daily ceiling $2.00 / $1.50 soft (pending pricing verification); `code.exec_python` retained for v1 with future web-search tools to land as separate egress-allowed predefined tools; OSS bucket `documents` in Singapore (`ap-southeast-1`); single Alibaba Cloud account with per-environment VPCs and tag-based RAM.
- ~60 `TODO(...)` items left for the implementation session, grouped into: corpus verification, model id pinning, Alibaba Cloud feature confirmations, numeric defaults, and submission artifacts.

Implementation: not started. Application code, IaC, and the eval dataset land in subsequent sessions and live outside this `docs/` tree.

## See also

- The project root [`README.md`](../README.md) for the elevator pitch, status, and entry points.
