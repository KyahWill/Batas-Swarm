# Batas Swarm

A multi-agent "AI legal aid office" for the Philippines. A Filipino user describes a situation in English, Filipino, or Taglish; the swarm interviews them, identifies the legal issues, retrieves the relevant statutes, runs an adversarial verification pass on every claim it makes, computes anything computable (separation pay, prescriptive deadlines, money claims), and produces two artifacts: a plain-language explanation in the user's register, and a **lawyer-ready case summary** with a referral to PAO, IBP legal aid, or DOLE/DTI conciliation.

The system provides **legal information and case preparation, never legal advice**.

> Submitted to **Track 3 — Agent Society** of the Global AI Hackathon Series with Qwen Cloud.

## Why this matters

Most Filipinos who run into a legal problem never see a lawyer about it. Cost, distance, time off work, and the chilling effect of not knowing what to ask are all working against them. PAO and IBP legal aid clinics are excellent but stretched. The first hour of nearly every legal-aid interaction is the same: extract facts, spot issues, point at the right statute, explain the realistic shape of a claim.

Batas Swarm compresses that first hour into a self-serve interaction and hands the user off to a real lawyer with a structured packet that makes the lawyer's job faster and the user's first meeting more productive. The value is **preparation and translation**, not adjudication.

## What is in this repo today

- **`docs/`** — full design documentation. 13 design docs across foundation / software architecture / cloud architecture / evaluation / compliance, plus 8 ADRs covering the locked decisions. Start at [`docs/README.md`](docs/README.md).
- **`apps/`** — application code (empty; lands in the implementation session).
- **`devops/`** — IaC and deployment scaffolding (empty; lands in the implementation session).
- **`data/`** — Data for the Eval harness Phase (empty; lands in the implementation session).

The design is locked first. Implementation follows.

## How the swarm works

Six agent kinds cooperate on each inquiry:

| Agent | Role |
|---|---|
| **Intake Interviewer** | Multi-turn fact extraction in EN/FIL/Taglish until the matter is legally sufficient. |
| **CEO / Triage** | Decomposes the intake into legal issues; consults a self-growing specialist catalog; spawns specialists. |
| **Dispatcher** (steady-state) | Routes bus traffic between specialists and the Verifier so the CEO is not the single hub. |
| **Specialist** (per issue) | Answers one issue grounded in retrieved corpus text. Specialists are catalog-first, generated-if-missed, validated-before-registered. |
| **Citation Verifier** | Adversarially challenges every legal claim and computation via independent re-retrieval and re-derivation. |
| **Synthesizer** | Assembles verified findings into the plain-language answer, the lawyer-ready case summary, and the referral block. |

Two interaction dynamics anchor the Track 3 framing:

- **A self-optimizing role catalog** — specialists generated on demand, validated, and registered for reuse, so the marginal cost of handling new topics drops over time.
- **An adversarial citation-verification loop** — every claim re-grounded against an immutable corpus before it reaches the user; deadlocks resolved by a deterministic drop-and-flag rule that preserves the positioning guarantee.

See [`docs/00-overview.md`](docs/00-overview.md) for the architecture diagram and the worked Cebu Taglish demo scenario.

## Scope

Two domains in v1, deliberately narrow:

- **Labor law** — illegal dismissal, wages, 13th-month pay, separation pay, money claims.
- **Consumer protection** — defective products, refunds, warranties.

Out-of-scope inquiries get a graceful "outside current coverage" response with the referral pathway, never an ungrounded answer. See [`docs/software/07-corpus-and-rag.md`](docs/software/07-corpus-and-rag.md).

## Cloud and inference

- **Qwen Cloud** — all model inference. Three tiers (`high` / `mid` / `fast`) pinned per session for replayability.
- **Alibaba Cloud** — orchestrator runtime (SAE), sandboxed tools and MCP servers (Function Compute), pub/sub bus (RocketMQ), working memory (Tair serverless KV), durable ledger + corpus vector index (Tablestore), object storage (OSS), secrets (KMS), observability (SLS / CloudMonitor / ARMS), API Gateway, VPC.

See [`docs/cloud/08-cloud-architecture.md`](docs/cloud/08-cloud-architecture.md) and [`docs/decisions/adr-0002-qwen-cloud-and-alibaba-cloud-split.md`](docs/decisions/adr-0002-qwen-cloud-and-alibaba-cloud-split.md).

## Tools, MCP, and Qwen Cloud Skills

The system's tools (statute retrieval, citation lookup, monetary computations, deadline math) are exposed as **MCP servers** — the same protocol internal agents and external MCP-compatible clients use. Closed-form `compute.*` tools are additionally wrapped as **Qwen Cloud Skills** where the platform supports it. The arbitrary-code execution path (`code.exec_python`) is internal-only and shares the same isolation model as the predefined tools. See [`docs/software/04-sandboxed-tool-runs.md`](docs/software/04-sandboxed-tool-runs.md) and [`docs/decisions/adr-0005-mcp-as-tool-boundary.md`](docs/decisions/adr-0005-mcp-as-tool-boundary.md).

## The positioning rule

This is the hard rule that constrains every other design choice: **the system provides legal information, never legal advice**. Enforcement is at four layers — agent prompts, an adversarial tone pass, an output template the runtime stamps on every response, and a UI surface that keeps the disclaimer and the "Consult a lawyer" call-to-action persistent.

Every output carries:

1. A heading disclaimer.
2. The plain-language explanation with citations.
3. Indicative computations labelled "verify with counsel."
4. A referral block (PAO / IBP / DOLE SEnA / DTI as relevant).
5. The lawyer-ready case summary as a downloadable artifact.
6. A footer disclaimer with the corpus version and date.

See [`docs/compliance/13-legal-positioning.md`](docs/compliance/13-legal-positioning.md).

## Measuring the gain

The eval harness compares three configurations on a fixed ~90-item eval set:

- **(a)** a single Qwen agent with the same corpus and tools,
- **(b)** the swarm without the Verifier,
- **(c)** the full swarm.

Headline metrics: citation accuracy, issue-spotting recall, computation correctness. Secondary: cost per inquiry, latency, positioning compliance. See [`docs/evaluation/11-eval-harness.md`](docs/evaluation/11-eval-harness.md).

## Status

- Design documentation: **complete** (13 docs + 8 ADRs).
- Application code: **not started**.
- Eval dataset: **not started**.
- IaC: **not started**.
- Demo video: **not recorded**.

Track 3 submission, demo video, and proof-of-Alibaba-Cloud-deployment artifacts are produced during the implementation session.

## Repository layout

```
qwen-hackathon/
  README.md                  ← you are here
  docs/                      ← design documentation (complete)
    README.md                ← reading order and index
    00-overview.md
    software/                ← 01..07
    cloud/                   ← 08..10
    evaluation/              ← 11
    compliance/              ← 12, 13
    decisions/               ← adr-0001..adr-0006
  apps/                      ← application code (to be added)
  devops/                    ← IaC and deployment (to be added)
```

## License

MIT. See `LICENSE` (added in the implementation session) and the repository About section.

## Acknowledgements

Built for the Global AI Hackathon Series with Qwen Cloud. The system stands on the work of the Philippine Public Attorney's Office and the Integrated Bar of the Philippines, whose access-to-justice mission this submission is designed to support, not replace.
