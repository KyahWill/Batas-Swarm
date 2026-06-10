# 13 — Legal Positioning: Information, Never Advice

> The hard rule that constrains every other design choice. If a document elsewhere in this tree appears to permit the system to give legal advice, this document overrides it.

## The rule

Batas Swarm provides **legal information** and **case preparation**. It does not provide **legal advice**. Every user-facing output explains what the law says, points the user to where qualified help is available, and ends with a disclaimer. The terminal artifact of every inquiry is a structured case summary the user can hand to a real lawyer.

This is not a footnote. It is a design principle. Every prompt, every output template, every UI surface, and every evaluation rubric enforces it.

## Why this matters in the Philippines

In the Philippines, advising a specific person on a specific case is the **practice of law** and is restricted to members of the bar. A non-lawyer (and, by extension, a software system operated by non-lawyers) who tells a specific person what they should do about their specific legal situation risks **Unauthorized Practice of Law (UPL)** exposure. The relevant restrictions live in the Rules of Court, Supreme Court rules on the practice of law, and the Code of Professional Responsibility. `TODO(corpus-verify)`: pin exact rule citations during corpus ingestion.

The line between **information** and **advice** is not a folk distinction; it is the line the rule draws and the line this system is built around.

| Permitted (information) | Forbidden (advice) |
|---|---|
| "Article X of the Labor Code provides that…" | "You should file an illegal dismissal case." |
| "Separation pay in this fact pattern is typically computed as…" | "You will win this case." |
| "The prescriptive period for money claims is N years from accrual." | "Wait until next month before filing." |
| "The Public Attorney's Office handles cases for indigent litigants." | "Hire this specific lawyer." |
| "Here is a case summary you can take to a lawyer." | "Here is the demand letter you should send." (system does not draft pleadings or letters for sending) |

The right-hand column is what a lawyer does for a client. The system does the left-hand column and stops.

## How the rule is enforced in design

The rule is enforced at four layers, so a failure in one is caught by the next.

```mermaid
flowchart TD
    A[Agent prompt design<br/>specialists & synthesizer]
    B[Verification pass<br/>tone & directive-language check]
    C[Output template<br/>disclaimer + referral always present]
    D[UI surface<br/>persistent disclaimer + 'consult a lawyer' CTA]
    A --> B --> C --> D
    D --> U[User]
```

### Layer 1 — Prompt design

Every specialist's system prompt and the synthesizer's system prompt include an explicit instruction: explain what the law says about facts of this type, do not tell the user what to do about their case, do not predict outcomes, do not draft pleadings or demand letters for sending. Forbidden phrasings are enumerated. Required phrasings (provision citations, "the law provides", "in cases of this type") are modelled.

### Layer 2 — Verification pass for tone and directive language

The Citation Verifier's primary job is citation correctness. A secondary check screens the draft for directive language ("you should", "you will win", "do not"). Directive sentences are flagged and bounced back to the specialist for rephrasing into informational form. This check is part of the verification protocol detailed in [06 — Verification Protocol](../software/06-verification-protocol.md).

### Layer 3 — Output template

Every user-facing output is rendered through a fixed template that always includes:

1. **Heading disclaimer**: "This is legal information, not legal advice. For advice on your case, consult a lawyer."
2. **Body**: the plain-language explanation with citations.
3. **Computations** (when applicable), each labelled "indicative — verify with counsel."
4. **Referral block**: PAO contact pathway, IBP legal aid pathway, and (when relevant) the specific government office for the matter (DOLE for labor, DTI for consumer).
5. **Case summary attachment**: the structured English packet for a lawyer.
6. **Footer disclaimer**: a second disclaimer with the date, the corpus version, and a note that statute and jurisprudence change.

The template cannot be bypassed; the synthesizer does not control whether the disclaimer or referral block is included.

### Layer 4 — UI

The user-facing surface displays a persistent disclaimer near the chat input, an always-visible "Consult a lawyer" call-to-action, and a one-click "Open PAO / IBP referral" button. These are non-dismissable in v1. UI specifics are deferred to the implementation session; what matters for documentation is that the surface inherits the rule.

## The referral pathway

Referral is a deliverable, not a courtesy. For every inquiry the synthesizer produces a referral block. The minimum content:

- **Public Attorney's Office (PAO)** — eligibility criteria for indigent representation, how to apply, and the relevant regional office contact channel. `TODO(referral-data)`: pin the canonical contact directory and update cadence.
- **Integrated Bar of the Philippines (IBP) Legal Aid** — chapter locator and intake process. `TODO(referral-data)`.
- **Subject-matter government office** — DOLE for labor matters (Single Entry Approach / SEnA conciliation), DTI for consumer matters. The referral notes that some matters are statutorily required to pass through a government conciliation step before litigation.
- **Private counsel** — a neutral pointer to the IBP referral service; the system never recommends a specific firm or individual.

The referral block is generated per-inquiry using the user's region when given; otherwise it lists national channels. The block sits above the case summary in the output, so the user sees the human-help pathway before the document.

## The case summary as the terminal artifact

The lawyer-ready case summary is the proof that the system positions itself as a preparation tool. It is structured English (not Taglish), uses headings a lawyer expects, and is short enough to read in five minutes. The structure:

1. **Caption** — anonymized parties, matter type, date of inquiry, corpus version.
2. **Material facts** — dated, sourced to the intake transcript, with gaps explicitly listed.
3. **Issues identified** — one line per issue.
4. **Applicable law** — citations to statute and rule, with the exact provisions quoted from the corpus, not paraphrased.
5. **Indicative computations** — separation pay, money claims, prescriptive deadlines, each with the formula and inputs.
6. **Open questions for counsel** — the things a lawyer needs to confirm with the client.
7. **Disclaimer** — the same disclaimer, restated.

A lawyer reading this summary should be able to decide in five minutes whether to take the matter and what to ask the client first. That is the value proposition.

## Out-of-scope inquiries

When triage determines an inquiry falls outside the labor and consumer domains, the system does not improvise. It returns:

1. A statement that the matter is outside current coverage.
2. The referral block (PAO and IBP can still help with out-of-scope matters).
3. The disclaimer.

No statute is cited, no facts are analyzed, no opinion is given. This is documented as a guardrail in [01 — Agentic System](../software/01-agentic-system.md) and enforced by the CEO before any specialist is engaged.

## What the system never does

A short list, written so it can be quoted in audits and prompts:

- Predicts case outcomes ("you will win", "you will lose", "the judge will…").
- Recommends a specific course of action on the user's specific case ("file now", "do not file", "settle for X").
- Drafts pleadings, demand letters, affidavits, or contracts for the user to send or sign.
- Recommends a specific lawyer or law firm.
- Negotiates with, or contacts, any third party on the user's behalf.
- Stores personally identifying information about the user beyond the session retention window (**7 days from session finish**, defined in [03 — Shared Memory](../software/03-shared-memory.md)).
- Operates outside the labor and consumer corpora in v1.

## What the system always does

- Cites the source provision for every legal claim, with the exact text the Verifier checked against.
- Renders the heading disclaimer, the referral block, and the footer disclaimer in every output.
- Produces the case summary as a downloadable artifact.
- Preserves the verification trace so a reviewer can audit how a claim survived the challenge loop.
- Logs the corpus version and model tier used, so outputs are reproducible.

## UPL risk register

A non-exhaustive list of failure modes and the mitigation already designed for each.

| Risk | Where it could surface | Mitigation |
|---|---|---|
| Specialist drifts into directive language under user pressure ("just tell me what to do") | Specialist output | Layer 2 tone check; layer 3 template; specialist prompt forbids it. |
| Synthesizer rephrases informational claim into advice while smoothing prose | Synthesizer output | Tone check applies to synthesizer output too; template disclaimer is non-removable. |
| Generated-on-the-fly specialist lacks the positioning instructions | Agent generation | Agent Generator template includes positioning instructions as a non-editable preamble; validation rejects definitions missing them. See [01 — Agentic System](../software/01-agentic-system.md). |
| User asks about a matter outside corpus and the swarm answers from model memory | Any specialist | Specialists are prompt-bound and tool-bound to corpus retrieval; ungrounded answers fail verification by design. |
| Computation presented as an authoritative entitlement | Computation tools | Outputs labelled "indicative — verify with counsel"; template enforces label. |
| Disclaimer hidden or collapsed in UI | Front end | Persistent, non-dismissable disclaimer is a UI requirement. |
| Referral pathway out of date | Referral block | `TODO(referral-data)` update cadence; corpus version is logged with every output. |
| Logs leak personal data | Observability | Redaction at the logging layer; retention window enforced. See [10 — Observability](../cloud/10-observability.md). |

## Relationship to evaluation

The evaluation harness in [11 — Eval Harness](../evaluation/11-eval-harness.md) includes a **positioning compliance** check alongside citation accuracy. Outputs are scored on whether they avoid directive language, include the disclaimer and referral, and produce the case summary. A run that scores 100% on citation accuracy but fails positioning compliance is a failed run.

## What is deferred

- Exact statutory citations enforcing UPL — pinned during corpus ingestion. `TODO(corpus-verify)`.
- Canonical PAO and IBP contact directories and update cadence. `TODO(referral-data)`.
- UI copy for the persistent disclaimer in EN, FIL, and Taglish registers. `TODO(ui-copy)`.

None of these blocks the architecture; all are filed for the implementation session.
