# 12 — Hackathon Mapping

> Where the design earns each Track 3 criterion, the submission checklist with owners, the judging-criteria alignment, and the demo video outline.

This document is the bridge between the architecture and the submission rules. It does not introduce new design; it cross-references the existing docs against what the hackathon requires.

## Track identification

**Track 3 — Agent Society.** The architecture is a multi-agent society with task decomposition, role assignment via a self-growing catalog, an adversarial verification dialogue, and a measurable gain over a single-agent baseline.

## Track 3 fit

Track 3 names three required elements. The system satisfies each:

### Task decomposition and role assignment

- The **CEO / Triage** agent decomposes an `IntakePacket` into one or more typed issues with topic tags (see [01](../software/01-agentic-system.md)).
- Each issue is routed to a specialist via a **catalog-first, generate-if-missed** policy (see [01](../software/01-agentic-system.md) "Catalog and generation").
- The **Agent Generator** synthesizes new Specialist Agent Definitions on demand, with non-editable preamble blocks and validated tool grants, and **registers** them in the persistent catalog so future sessions reuse them. This is the self-optimization story.

### Dialogue and negotiation

- The **Intake Interviewer** conducts a structured multi-turn interview in EN/FIL/Taglish until the matter is legally sufficient (see [01](../software/01-agentic-system.md), [05](../software/05-task-lifecycle.md)).
- The **specialist ↔ Verifier** challenge loop is the system's core conflict-resolution mechanism: every legal claim is held until verification passes; failed claims are returned with structured `findings` and rounds bounded by `max_verification_rounds_per_claim`; deadlocks resolved by the CEO arbiter rule (see [06](../software/06-verification-protocol.md)).
- Resolution traces are preserved in `verification_traces` and rendered live in the demo (see [10](../cloud/10-observability.md)).

### Measurable gain over a single-agent baseline

- The eval harness in [11](../evaluation/11-eval-harness.md) defines three configurations: (a) single agent, (b) swarm without Verifier, (c) full swarm. Headline metrics — citation accuracy, issue-spotting recall, computation correctness, cost per inquiry, latency, positioning compliance — are reported per configuration.
- The harness pinpoints the Verifier's specific contribution via the (b)→(c) delta, not just the swarm's gross gain.

## Judging-criteria alignment

The hackathon names four judging criteria. The design earns each.

### Innovation

| Element | Where it lives |
|---|---|
| Self-optimizing specialist catalog (validate, register, dedupe, quarantine) | [01](../software/01-agentic-system.md) |
| Adversarial verification with deterministic finding kinds and bounded rounds | [06](../software/06-verification-protocol.md) |
| MCP servers as the agent-tool boundary; the same tools serve internal agents and external MCP clients | [04](../software/04-sandboxed-tool-runs.md), [ADR 0005](../decisions/adr-0005-mcp-as-tool-boundary.md) |
| Qwen Cloud Skills as a complementary distribution of the same handlers | [04](../software/04-sandboxed-tool-runs.md) |
| Live swarm visualization for the demo, reading the same SLS stream operators use | [10](../cloud/10-observability.md) |
| Positioning rule enforced at four layers — prompt, tone-pass verification, template, UI | [13](13-legal-positioning.md) |

### Technical Depth

| Element | Where it lives |
|---|---|
| Modular agent layer with versioned `AgentDefinition` and non-editable preamble blocks | [01](../software/01-agentic-system.md) |
| Typed message envelope and payload schemas, idempotent at-least-once delivery, per-key ordering | [02](../software/02-communication.md) |
| Three-tier memory with explicit consistency guarantees and retention policy | [03](../software/03-shared-memory.md) |
| Two execution modes (predefined tools and arbitrary code) sharing one isolation model | [04](../software/04-sandboxed-tool-runs.md) |
| Provenance discipline: `text_hash` from corpus → retrieval → claim → re-fetch → verification | [04](../software/04-sandboxed-tool-runs.md), [07](../software/07-corpus-and-rag.md) |
| RAM-role design with path-scoped sandbox policies; subnet egress denial | [09](../cloud/09-security-isolation.md) |
| ARMS tracing joining SAE → FC → sandbox; structured SLS with redaction; CloudMonitor swarm metrics | [10](../cloud/10-observability.md) |
| Replay and ablation hooks (counterfactual, frozen-prompt, catalog) | [11](../evaluation/11-eval-harness.md) |
| Governance limits enforced in both application and cloud layers (defense in depth) | [01](../software/01-agentic-system.md), [09](../cloud/09-security-isolation.md) |

### Problem Value

| Element | Where it lives |
|---|---|
| Access-to-justice framing — Philippines, two high-volume domains, ordinary users | [00](../00-overview.md) |
| Information-not-advice positioning — never gives advice, always refers | [13](13-legal-positioning.md) |
| Referral pathway to PAO, IBP, DOLE SEnA, DTI built into every output | [13](13-legal-positioning.md), [05](../software/05-task-lifecycle.md) |
| Lawyer-ready case summary as terminal artifact (the value to PAO/IBP intake) | [13](13-legal-positioning.md), [05](../software/05-task-lifecycle.md) |
| Out-of-scope inquiries get the referral path, never an ungrounded answer | [05](../software/05-task-lifecycle.md), [07](../software/07-corpus-and-rag.md) |

### Presentation

| Element | Where it lives |
|---|---|
| Live swarm visualization showing decomposition, generation, and a verification challenge resolving | [10](../cloud/10-observability.md) — flagged as demo deliverable |
| Demo video script anchored to the Cebu Taglish demo scenario | [Demo video outline](#demo-video-outline) below |
| Architecture diagrams in every section | docs 00, 01, 02, 04, 05, 06, 08, 09, 10 |
| Benchmark table in README and as the closing video card | [11](../evaluation/11-eval-harness.md) |

## Submission checklist

| Item | Status / Source | Owner | Notes |
|---|---|---|---|
| Public repo | `TODO(repo-public)` | implementer | The submission requires public access; the docs directory is the README's anchor for design. |
| Open source license, visible in repo About section | **MIT** | implementer | `LICENSE` file added in implementation; About section updated. |
| Architecture diagram (rendered, not just Mermaid source) | overview diagram in [00](../00-overview.md); cloud topology in [08](../cloud/08-cloud-architecture.md); span tree in [10](../cloud/10-observability.md) | implementer | Render to PNG/SVG and link from README. |
| Proof-of-Alibaba-Cloud-deployment code file | OSS-backed corpus chunk writer (identified in [08](../cloud/08-cloud-architecture.md)) | implementer | Linked from README's "Proof of Alibaba Cloud deployment" section. `TODO(proof-file)` resolves the exact path. |
| Sub-3-minute demo video | [Demo video outline](#demo-video-outline) below | implementer | Recorded once the live swarm visualization is functional. |
| Text description (problem, solution, architecture summary) | Composed from [00](../00-overview.md) and this doc | implementer | Lands in README. |
| Track identification | Track 3 — Agent Society | implementer | Stated in README header and submission form. |
| Benchmark numbers | Output of [11](../evaluation/11-eval-harness.md) | implementer | Lands in README and demo closing card. |
| Disclaimer and referral pathway documented | [13](13-legal-positioning.md) | done at design level | Verifiable at runtime via positioning compliance metric in [11](../evaluation/11-eval-harness.md). |
| Qwen Cloud usage documented | [08](../cloud/08-cloud-architecture.md) "Qwen Cloud client" | done at design level | Pin model ids in runtime config during implementation. |

## Demo video outline

A single 2:50 video. Times are targets, not hard caps. The script anchors on the demo scenario from [00](../00-overview.md): a worker in Cebu, dismissed without notice or hearing, asking in Taglish about separation pay and timing.

| Time | Beat | Content |
|---|---|---|
| 0:00–0:15 | Hook | The access-to-justice gap stated in one line. "Most Filipinos with a labor claim never see a lawyer about it." Cut to the user typing the Cebu Taglish question. |
| 0:15–0:35 | Intake | Show the Intake Interviewer asking two clarifying questions. Side panel: phase indicator → Intake. |
| 0:35–0:55 | Triage and catalog | Show the CEO decomposing into two issues. Side panel animates: "Looking up Labor Specialist in catalog → reuse." Briefly note that on first run for a new domain the catalog *generates* a specialist; cut to a small inset showing the validation pass succeeding. |
| 0:55–1:30 | Specialist + Verification (the centerpiece) | Show specialist B emitting a prescriptive-deadline claim with the wrong accrual basis. Verifier finding flashes on screen: `computation_inputs_mismatch`. Specialist B revises; round 2 signs off. The two-round trace renders as a small diff. This is the Track 3 "dialogue and negotiation" moment. |
| 1:30–2:00 | Synthesis and output | Show the synthesized Taglish answer, the lawyer-ready English case summary with citations and indicative computations, and the PAO/IBP/DOLE referral block. Disclaimer is visible the entire time. |
| 2:00–2:30 | Architecture flash | Cut to the architecture diagram. Voiceover names: Qwen Cloud for inference, Alibaba Cloud for orchestration/sandboxes/storage/bus, MCP servers as the tool boundary, catalog as the self-optimization mechanism. |
| 2:30–2:50 | Numbers and close | Closing card with the (a)/(b)/(c) benchmark table from [11](../evaluation/11-eval-harness.md). Voiceover: the citation-accuracy gain, the cost/latency trade-off named honestly, and the access-to-justice promise restated. |

What the video does **not** show:

- A talking head explaining the design — the visualization carries it.
- Code on screen — the proof-of-deployment is linked in the README, not narrated.
- Out-of-scope demonstrations — covered by metrics in the closing card, not by a separate beat (the 2:50 budget cannot absorb it).

`TODO(video-rendering)`: pin the recording environment (which environment from [08](../cloud/08-cloud-architecture.md) — `demo`), the captioning approach (Taglish on-screen subtitles for non-Filipino judges), and the closing-card data source (live from latest eval run vs hard-coded snapshot).

## Risks to the submission

A short list so the team can clear them before submission, not during.

| Risk | Mitigation |
|---|---|
| Eval numbers not ready in time for the video | Run the harness twice: one rough cut for the video, one production run for the README. Both pin their `dataset_version`. |
| Live visualization breaks on demo day | Pre-record a backup take with the same script and visualization on a fixed session id. Use only if live fails. |
| Proof-of-deployment file is unclear to judges | README's "Proof of Alibaba Cloud deployment" section names the file, links to it, and includes a one-line "what it does" caption. |
| Qwen Cloud credit exhausted mid-evaluation | Daily ceiling + per-session budget caps from [01](../software/01-agentic-system.md) and [08](../cloud/08-cloud-architecture.md). Eval runs are scheduled, not on-demand. |
| Positioning compliance regression in a late change | Positioning compliance is a release blocker per [11](../evaluation/11-eval-harness.md). Any change that drops it below 100% on the positioning red-team subset reverts. |
| Corpus licensing question raised by judges | Three corpus-licensing work streams (OG, LawPhil, SC E-Library) run parallel to implementation per [07](../software/07-corpus-and-rag.md); default-safe fallback per unconfirmed source is operator-aid-only (no redistribution of that source's text). |

## What this doc owes the team

A path from "design exists in `docs/`" to "submission accepted":

1. The track is named (Track 3).
2. Each required element is named *and* pointed to in the design.
3. Each judging criterion has its earned-credit anchors.
4. The checklist names what still needs to be produced (license, repo, video, rendered diagrams, eval numbers, proof-file path).
5. The video has a script with timings.
6. The risks are listed, with mitigations.

If, at submission time, every `TODO(...)` referenced here is closed, the submission is ready.

## Open questions

- `TODO(repo-public)`: timing of repo going public.
- `TODO(proof-file)` from [08](../cloud/08-cloud-architecture.md): final path of the Alibaba Cloud proof file.
- `TODO(video-rendering)`: recording environment, captioning, closing-card data source.
- `TODO(eval-dataset-version-for-readme)`: which dataset version's numbers land in the README.
