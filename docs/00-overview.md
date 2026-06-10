# 00 — Overview

> Vision, the access-to-justice problem, the positioning rule, the demo scenario, and a glossary for the rest of the docs.

## What Batas Swarm is

Batas Swarm is a multi-agent "AI legal aid office" for the Philippines. An ordinary user — a dismissed worker, a buyer stuck with a defective product, a relative trying to help — describes their situation in English, Filipino, or Taglish. The swarm conducts a structured interview, identifies the legal issues, retrieves the relevant Philippine statutes and rules, runs an adversarial verification pass on every legal claim it makes, performs any computations the matter requires (separation pay, prescriptive deadlines, money claims), and produces two artifacts:

1. A plain-language explanation of what the law says about the user's situation, with citations, and
2. A **lawyer-ready case summary** the user can hand to the Public Attorney's Office (PAO), an Integrated Bar of the Philippines (IBP) legal aid clinic, or a private counsel.

The system never tells the user what to do. It explains what the law says and how to get help.

## Why this matters: the access-to-justice gap

Most Filipinos who run into a legal problem never see a lawyer about it. The reasons are well known: cost, distance, time off work, and the chilling effect of not understanding the system well enough to even know what to ask. PAO and IBP legal aid clinics are excellent but stretched. The first hour of nearly every legal aid interaction is the same hour: extracting facts, spotting issues, pointing the user at the right statute, and explaining the realistic shape of a claim.

Batas Swarm is designed to compress that first hour into a self-serve interaction, then hand the user off to a real lawyer with a structured packet that makes the lawyer's job faster and the user's first meeting more productive. The system's value is **preparation and translation**, not adjudication.

## The hard positioning rule: information, never advice

In the Philippines, advising a specific person on a specific case is the practice of law, restricted to bar members. Batas Swarm provides **legal information**: what statutes say, what the courts have held, how computations work, what documents matter, and where to get qualified help. It does not say "you should sue" or "you will win." Every output carries a disclaimer and a referral path. Full treatment of this rule lives in [13 — Legal Positioning](compliance/13-legal-positioning.md); every other doc in this tree inherits the rule.

## The demo scenario (used throughout the docs)

A worker in Cebu writes, in Taglish: *"Dismissed ako last month, walang notice, walang hearing. May separation pay ba ako? At pwede pa ba akong mag-file?"*

The swarm:

1. **Interviews** the user — date of dismissal, tenure, position, wage, presence/absence of the twin-notice requirement.
2. **Triages** into two issues: (a) procedural and substantive due process in dismissal, (b) money claims and prescriptive period.
3. **Generates or reuses** a Labor Law specialist from the catalog.
4. **Retrieves** the relevant Labor Code provisions and the controlling jurisprudence summaries from the corpus.
5. **Computes** separation pay and the prescriptive deadline from the dismissal date.
6. **Verifies** every citation against the corpus and every number against a sandboxed calculator.
7. **Synthesizes** a plain-language answer in Taglish plus a structured English case summary for a lawyer, with PAO and IBP referrals and the disclaimer.

This scenario reappears as the worked example in the software, cloud, and demo-video docs.

## The swarm at a glance

```mermaid
flowchart LR
    U[User<br/>EN/FIL/Taglish] --> I[Intake<br/>Interviewer]
    I --> C[CEO / Triage]
    C -->|consult catalog| K[(Role Catalog)]
    C -->|spawn if missing| G[Agent Generator]
    G --> K
    C --> S1[Specialist:<br/>Labor]
    C --> S2[Specialist:<br/>Consumer]
    S1 -->|claims| V[Citation Verifier]
    S2 -->|claims| V
    V -->|challenge| S1
    V -->|challenge| S2
    V -->|verified| Y[Synthesizer]
    Y --> O[Plain-language answer<br/>+ Case summary<br/>+ Referral + Disclaimer]
    O --> U
    subgraph Tools [Sandboxed tool runs]
        T1[Statute retrieval]
        T2[Computation]
        T3[Deadline math]
    end
    S1 -.uses.-> Tools
    S2 -.uses.-> Tools
    V -.uses.-> T1
```

Details of each component live in their own docs; this diagram is the map.

## How the swarm self-optimizes

The CEO is **catalog-first**. When triage produces an issue, the CEO checks a persistent **role catalog** for a specialist that already handles that topic. If one exists, it is reused. If none matches, an **Agent Generator** synthesizes a new specialist definition — system prompt, tool grants, model tier, permission scope — validates it against governance rules, and registers it for future reuse. Over many sessions the catalog grows from a small seed (Labor, Consumer) into a richer roster, and the marginal cost of handling each new issue drops. This is one of the two centerpiece dynamics for Track 3.

## The adversarial verification loop

The other centerpiece is the specialist-verifier dialogue. Every legal claim a specialist makes is held until the **Citation Verifier** signs off. The Verifier independently re-retrieves the cited provision, checks the quoted text against the source, and re-runs any computation. Disagreements trigger a bounded challenge-and-revise loop with an explicit arbitration rule when consensus is not reached. The full protocol is in [06 — Verification Protocol](software/06-verification-protocol.md). The point: the user never sees an unchecked legal claim, and the trace of the disagreement is preserved as part of the system's transparency story.

## Scope is narrow on purpose

Two domains in v1:

- **Labor law** — illegal dismissal, wages, 13th-month pay, separation pay, money claims.
- **Consumer protection** — defective products, refunds, warranties.

Both are high-volume areas where ordinary Filipinos hit legal walls. Out-of-scope inquiries (criminal defense, family law, tax) receive a graceful "outside current coverage" response with the referral path. The system never produces an ungrounded answer to a question outside its corpus. Corpus design is detailed in [07 — Corpus and RAG](software/07-corpus-and-rag.md).

## Glossary

| Term | Meaning |
|---|---|
| **Agent Society** | The Track 3 framing: cooperating agents with role assignment, dialogue, and a measurable gain over a single agent. |
| **CEO / Triage** | The top-level orchestrator that decomposes an intake into issues and assigns specialists. |
| **Role Catalog** | A persistent registry of validated specialist agent definitions, looked up before generation. |
| **Agent Definition** | The structured spec for an agent: system prompt, tool grants, model tier, permission scope, version. |
| **Specialist** | A subject-matter agent (for example Labor Law Specialist) answering a single issue from the corpus. |
| **Citation Verifier** | An adversarial agent that challenges legal claims by re-retrieving from the corpus and re-running computations. |
| **Synthesizer** | The agent that assembles verified findings into the user-facing artifacts. |
| **Dispatcher** | A steady-state routing identity created by the CEO to subscribe to message-bus topics directly. Deterministic routing code, not a model-backed agent (ADR 0008). |
| **Sandboxed Tool Run** | An isolated execution of either a predefined tool or arbitrary per-task code, with timeout, memory, RAM-role, and egress limits. |
| **MCP server** | A Model Context Protocol server exposing the system's tools so external agents and clients can consume them. |
| **Qwen Cloud Skills** | Qwen Cloud's skill-packaging mechanism. Treated as a complementary distribution of the tool surface. Verification `TODO(skills-verification)`. |
| **PAO** | Public Attorney's Office — government legal aid for indigent litigants. |
| **IBP** | Integrated Bar of the Philippines — runs legal aid clinics. |
| **UPL** | Unauthorized Practice of Law. The risk the positioning rule exists to mitigate. |
| **Case summary** | The terminal artifact: a structured English packet a lawyer can read in five minutes. |
| **Inquiry** | One end-to-end user session, from intake to delivered artifacts. |

## What this doc tree contains

- **`software/`** — How the swarm works: agents, communication, memory, tools, lifecycle, verification, corpus.
- **`cloud/`** — How it runs on Alibaba Cloud, plus security and observability.
- **`evaluation/`** — The harness that measures whether the swarm beats a single-agent baseline.
- **`compliance/`** — Hackathon mapping and the legal-positioning rule.
- **`decisions/`** — ADRs for every significant locked choice.

The reading order for new contributors: this doc, then [13 — Legal Positioning](compliance/13-legal-positioning.md), then `software/01` onward.
