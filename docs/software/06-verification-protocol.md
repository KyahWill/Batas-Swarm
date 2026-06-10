# 06 — Verification Protocol

> The adversarial dialogue between specialists and the Citation Verifier: claim format, the challenge loop, finding kinds, arbiter escalation, the tone pass, and the trace preserved for display and evaluation.

This protocol is one of two Track 3 centerpieces (the other is the catalog dynamic in [01](01-agentic-system.md)). It is the system's mechanism for conflict resolution between agents, and it is the reason a user can be told "the system never showed you an unchecked legal claim."

## The premise

Specialists are good at producing plausible legal text. Plausibility is not the goal — **groundedness** is. The Verifier exists because a single agent grading its own output produces a worse cost/quality curve than two agents adversarially negotiating. The eval harness in [11](../evaluation/11-eval-harness.md) measures this directly: configurations (a) single agent, (b) swarm without Verifier, and (c) full swarm.

The Verifier does not "judge persuasiveness." It performs three concrete checks:

1. **Existence and identity.** Does every cited provision resolve in the corpus, at the corpus version this session is pinned to?
2. **Text match.** Does the text the specialist quoted match the corpus text the citation resolves to, under a tolerant comparison (whitespace, punctuation) but not under paraphrase?
3. **Computation correctness.** Does the computation re-derive to the same number using either a `compute.*` formula or arbitrary code the Verifier independently constructs?

A fourth check — directive-language tone — applies to specialist drafts and synth drafts, described separately in [Tone pass](#tone-pass).

## Claim format

Every check operates on a structured `claim` (full schema in [02](02-communication.md)). Two kinds:

### Legal claim

```yaml
kind: legal
claim_id: 01J...
issue_id: 01J...
statement: "<the assertion in prose>"
citations:
  - corpus_id: ...
    provenance:
      source: official_gazette
      document_id: ...
      provision: "Art. ___"     # TODO(corpus-verify)
      retrieved_text_hash: ...
    quoted_text: "<the exact substring the specialist relied on>"
    rationale: "<one sentence: how this provision supports the statement>"
language_register: en
```

Two requirements that look small and are not:

- **`quoted_text` is mandatory and exact.** A specialist that wants to claim "Article X provides Y" must quote the substring it relied on. Not a paraphrase, not an "according to." Without `quoted_text` the Verifier cannot perform check 2 and the claim fails.
- **`retrieved_text_hash` must come from a real tool result.** The Verifier confirms the hash exists in `message_log` as a `statute.search` or `statute.fetch` output bound to this `correlation_id`. Specialists cannot hand-wave a hash; it has to be one they actually retrieved.

### Computation claim

```yaml
kind: computation
claim_id: 01J...
issue_id: 01J...
statement: "Indicative separation pay: PHP 75,000."
computation:
  formula_id: separation_pay.v1
  tool_run_id: 01J...
  inputs: { tenure_months: 50, last_monthly_wage: 18000, cause_class: ..., ... }
  output: { amount: 75000, currency: PHP }
reference:
  corpus_id: ...
  provenance: { ... }
  quoted_text: "<provision text anchoring the formula>"
```

Computation claims carry both the formula provenance (which corpus provision underwrites the formula) and the run provenance (the `tool_run_id` from [04](04-sandboxed-tool-runs.md)). The Verifier checks the inputs against the `IntakePacket` facts and re-runs the formula independently.

## The challenge loop

```mermaid
sequenceDiagram
    participant S as Specialist
    participant V as Verifier
    participant T as Tools (MCP)
    participant C as CEO

    S->>V: specialist.claim (round 1)
    V->>T: re-retrieve / re-compute
    T-->>V: results (with text_hash / output)
    alt all checks pass
        V->>C: verifier.signoff (rounds_taken=1)
    else any blocker
        V-->>S: verifier.challenge (round 1 findings)
        S->>T: revise (re-retrieve / re-compute / re-quote)
        S->>V: specialist.claim (round 2, revised)
        V->>T: re-verify
        alt pass
            V->>C: verifier.signoff (rounds_taken=2)
        else still failing & round < max
            V-->>S: verifier.challenge (round 2 findings)
            S->>V: specialist.claim (round 3, revised)
        else still failing & round == max
            V->>C: arbiter.request
            C-->>V: arbiter.decision (drop_and_flag)
            C-->>S: arbiter.decision
        end
    end
```

### Round mechanics

- `max_verification_rounds_per_claim = 3` (default; tuned by the eval harness).
- Each round is one challenge + one revision. Round 1 is the initial submission + verification.
- The Verifier does not partially accept. A claim either signs off or comes back with findings. This avoids a mode where the Verifier "negotiates" and the specialist degrades the claim incrementally.
- The Verifier's tool calls are independent: it calls `statute.search`, `statute.fetch`, `citation.lookup`, and `compute.*` from its own RAM-role identity, against the corpus, and compares to the specialist's submission. It does not see the specialist's `tool_run` outputs except via the persisted blobs (per [04](04-sandboxed-tool-runs.md)), so it cannot be poisoned by them.

### Finding kinds

The Verifier emits structured findings on a challenge. Each has a `severity` (`blocker` or `warning`) and a `kind`:

| Finding kind | What triggers it | Severity | Typical remedy |
|---|---|---|---|
| `citation_missing` | A statement asserts a legal proposition but has no citation. | blocker | Specialist must add a citation. |
| `citation_unresolved` | A citation does not match any corpus row. | blocker | Specialist must re-search or drop the claim. |
| `citation_mismatch` | The cited provision exists, but `quoted_text` is not a substring of the provision's text. | blocker | Specialist must re-quote or change citation. |
| `quote_paraphrased` | `quoted_text` is approximately but not exactly in the provision. | blocker | Same as above. |
| `text_hash_mismatch` | `retrieved_text_hash` does not match the corpus chunk the citation resolved to. | blocker | Specialist must re-retrieve. |
| `scope_violation` | The cited provision is from a domain outside the specialist's `permission_scope.corpus_domains`. | blocker | Drop or escalate to a properly scoped specialist via the CEO. |
| `computation_wrong` | Re-derivation produces a different numeric output. | blocker | Specialist must re-run with corrected inputs or drop. |
| `computation_inputs_mismatch` | Inputs to the formula do not match the `IntakePacket`. | blocker | Specialist must re-run with intake-grounded inputs. |
| `formula_anchor_missing` | A computation claim lacks a `reference` to the corpus provision anchoring the formula. | blocker | Specialist must add the reference. |
| `directive_language` | Statement uses "you should", "you will win", or another listed forbidden phrasing. | blocker | Specialist must rephrase. |
| `overclaim` | Statement asserts certainty beyond what the cited provision supports. | warning | Specialist may soften phrasing; warning alone does not block sign-off if no blockers present. |
| `ambiguous_citation` | A citation string resolves to multiple corpus rows above threshold. | warning | Specialist may disambiguate; warning alone does not block. |

Warnings are surfaced to the case summary's open-questions section even when sign-off succeeds.

### The Verifier's internal pass

For each claim, the Verifier executes a fixed pipeline. The pipeline is deterministic enough that the Verifier's prompt has narrow latitude; this is intentional, because we do not want the Verifier to argue tone with the specialist.

1. **Schema check.** Reject malformed claims (missing `quoted_text`, missing `formula_id` for computation, etc.).
2. **Identity check.** `citation.lookup` on each cited `provision` string and `corpus_id`. Mismatches → `citation_unresolved` or `citation_mismatch`.
3. **Hash check.** `statute.fetch` by `corpus_id` and compare `text_hash`. Mismatches → `text_hash_mismatch`.
4. **Text-match check.** `quoted_text` must appear as a substring of the provision under a tolerant normalization (collapse whitespace, drop quotation marks). Otherwise → `quote_paraphrased`.
5. **Scope check.** Cited provision's domain ∈ specialist's `permission_scope.corpus_domains`. Otherwise → `scope_violation`.
6. **Computation re-derivation** (for computation claims). Re-run the formula (or a Verifier-constructed alternative path if the specialist used `code.exec_python`) with inputs cross-checked against the `IntakePacket`. Otherwise → `computation_wrong` or `computation_inputs_mismatch`.
7. **Tone scan.** Scan `statement` and `rationale` for directive phrasings. Otherwise → `directive_language`.
8. **Overclaim heuristic.** Compare statement strength to the provision's actual permissive/mandatory language. Conservative — only fires on clear overclaims (e.g., asserting an entitlement when the provision says "may"). → `overclaim` warning.

If steps 1–7 produce zero blockers, the claim signs off. Warnings ride along to the trace.

## Arbiter escalation

The CEO is the arbiter in v1. There is no third agent; introducing one would deepen the recursion and we cap recursion at 2 (see [01](01-agentic-system.md)).

### When escalation triggers

| Trigger | Detection | Action |
|---|---|---|
| `max_verification_rounds_per_claim` hit | `verification_round_counts[claim_id] == max` | `arbiter.request` on the bus. |
| Loop detected | Same `(quoted_text, retrieved_text_hash, finding_kinds)` tuple repeats across rounds | `arbiter.request` immediately, even before max rounds. |
| Verifier flips | Verifier sign-offs and then a second-pass run challenges (rare, only if a Verifier re-run is triggered by the runtime) | `arbiter.request`. |

### What the arbiter does

The v1 arbiter rule is intentionally simple:

> **Drop the disputed claim and flag it.**

The CEO does not adjudicate the legal substance. It does not pick a side. It records the dispute in the verification trace with `outcome: dropped_by_arbiter`, the issue is allowed to resolve on its other claims (if any), and the dropped claim is surfaced in the case summary's gaps list as: "An assertion about X could not be verified; consult counsel for confirmation." Where the disputed claim was the *only* claim under an issue, the issue resolves as `escalated` and the gap is reported at the issue level instead.

Why this rule and not "majority wins" or "trust specialist on second try":

- The system's positioning ([13](../compliance/13-legal-positioning.md)) is that the user never sees an unchecked legal claim. A claim that cannot be verified in `max_rounds` is, by definition, an unchecked legal claim.
- Surfacing the gap honestly is more aligned with the access-to-justice mission than guessing.
- The eval harness reports `drop_rate` and `arbiter_invocations_per_session` so we can see whether the rule is too aggressive in practice.

`TODO(arbiter-v2)`: revisit after the eval whether a richer arbiter (e.g., a separate arbiter agent that can request a second-opinion retrieval) materially improves quality at acceptable cost. Out of scope for v1 documentation.

## Tone pass (Synthesizer drafts)

The Verifier is reused for a second mode that operates on `synth.draft` rather than `specialist.claim`. The pipeline differs:

1. **Template-presence check.** Heading disclaimer present? Referral block present? Footer disclaimer present? (Template insertion is runtime-enforced; this check catches a runtime bug rather than a Synthesizer slip.)
2. **Directive-language scan.** Same forbidden-phrase list as the specialist tone scan.
3. **Citation pass-through check.** Every citation in the user-facing answer must trace back to a `signed_off` claim. The Synthesizer cannot invent a citation while smoothing prose.
4. **Computation pass-through check.** Every number in the user-facing answer must trace back to a `signed_off` computation claim's output.
5. **Register check.** The plain-language answer's language matches the user's register (per `IntakePacket.locale`). The case summary is in English regardless.

A failed tone pass returns `synth.draft` to the Synthesizer with findings; the Synthesizer revises. The same `max_verification_rounds` cap applies; if exceeded, the CEO arbiter rule applies: drop the offending claim from the draft (only that claim — the surrounding answer survives) and surface the gap.

## Verification trace

Every claim that goes through the protocol produces a row in `verification_traces` (see [03](03-shared-memory.md)). The trace is the artifact the demo UI animates and the eval harness scores.

```yaml
claim_id: 01J...
correlation_id: 01J...
session_id: 01J...
issue_id: 01J...
rounds:
  - round: 1
    submission_message_id: ...
    submitted_at: ...
    verifier_findings:
      - severity: blocker
        kind: citation_mismatch
        detail: "Cited Art. ___ does not contain 'twin notice' phrasing in retrieved chunk."
        evidence_refs:
          - tool_run_id: ...   # verifier's re-fetch
          - corpus_id: ...
    outcome: revise
  - round: 2
    submission_message_id: ...
    submitted_at: ...
    verifier_findings: []
    outcome: signed_off
outcome: signed_off
final_claim_text: "..."
final_citations:
  - corpus_id: ...
    provision: "Art. ___"
    retrieved_text_hash: ...
    quoted_text: "..."
warnings_carried_forward:
  - kind: ambiguous_citation
    detail: "..."
tone_check_result: passed
```

### Why traces are surfaced, not hidden

A swarm whose dialogue is invisible is indistinguishable, in a demo, from a single-agent response. The trace is the proof of work. The demo video script in [12](../compliance/12-hackathon-mapping.md) shows a `citation_mismatch` finding on screen, the specialist's revision, and the second-round sign-off — that is the Track 3 "dialogue and negotiation" story in concrete form. The eval harness reports `mean_rounds_per_claim`, `challenge_rate`, and `correction_rate` (claims that were wrong on round 1 and right on round 2) as headline numbers.

`TODO(trace-ui)`: pin the demo UI representation — likely a vertical timeline per claim with the diff between round N submission and round N+1 highlighted.

## Worked example: the demo's wrong-deadline correction

Same demo as [00](../00-overview.md) and [01](01-agentic-system.md). Specialist B is computing the prescriptive deadline for money claims from dismissal date `2026-05-10`.

**Round 1 submission (excerpt):**

```yaml
kind: computation
statement: "Prescriptive deadline for money claims: 2029-05-10 (3 years from filing)."
computation:
  formula_id: prescriptive_deadline.v1
  tool_run_id: tr-001
  inputs: { event_date: 2026-05-10, matter_kind: money_claims, accrual_basis: filing }
  output: { period_years: 3, deadline_date: 2029-05-10 }
reference: { corpus_id: ..., provision: "Art. ___" }
```

**Verifier's checks:**

1. Citation resolves: ok.
2. Hash matches: ok.
3. Quoted text matches: ok.
4. Computation re-derivation: Verifier reads the corpus provision and observes the period runs from **accrual** (the cause-of-action date), not from filing. The Verifier re-runs `compute.prescriptive_deadline` with `accrual_basis: accrual` and gets `2029-05-10` only by coincidence here — but the **inputs** are misaligned with the corpus.

**Round 1 finding:**

```yaml
kind: computation_inputs_mismatch
severity: blocker
detail: "Formula input accrual_basis=filing is inconsistent with the cited provision, which runs the period from accrual."
evidence_refs:
  - corpus_id: ...
    retrieved_text_hash: ...
```

**Round 2 submission:** Specialist B re-runs `compute.prescriptive_deadline` with `accrual_basis: accrual`, gets the corrected deadline, resubmits.

**Round 2:** Verifier confirms; `signoff`.

The trace stores both rounds. The demo UI shows the round-1 input, the finding, and the round-2 input with the diff highlighted. The corrected deadline appears in the user-facing answer and the case summary; the round-1 wrong-input version never reaches the user.

## What the protocol guarantees, and what it does not

| Guaranteed | Not guaranteed |
|---|---|
| Every legal claim in user-facing output has a citation that resolves in the pinned corpus and whose quoted text appears in the source. | Citations are to the *best* provision — only that they are to a real one that supports the claim. |
| Every numeric claim re-derives under the same formula and inputs. | The chosen formula is the right formula for the user's exact subclassification; that is a counsel question, surfaced as a warning. |
| Disputes hit a bounded round budget and are resolved by drop-and-flag. | Substantive correctness on contested points; that is, deliberately, a referral. |
| Traces are reconstructable for replay and audit. | Traces are minified for size; warnings may be merged across rounds. |
| Directive language is removed before delivery. | Every nuance of register is preserved; light prose smoothing happens in Synthesis. |

## Open questions

- `TODO(arbiter-v2)`: evaluate richer arbitration after v1 data.
- `TODO(trace-ui)`: demo-time visual representation of traces.
- `TODO(verifier-tier)`: confirm the Verifier runs on the same `high` tier as specialists; current default is yes.
- `TODO(round-cap-tuning)`: revisit `max_verification_rounds_per_claim` after eval — too low risks losing recoverable claims, too high risks budget burn.
- `TODO(tolerant-text-match)`: pin the normalization rules (whitespace, smart quotes, en-dashes, ligatures) so the text-match check does not bounce on cosmetic differences.
- `TODO(scope-cross-reference)`: when a labor specialist cites a procedural rule outside its declared domain, do we relax the scope check for a fixed allowlist of cross-cutting provisions, or do we require routing to a specialist that owns that domain?
