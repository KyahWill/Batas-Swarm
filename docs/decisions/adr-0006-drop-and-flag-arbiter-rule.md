# ADR 0006 — Drop-and-flag arbiter rule

- **Status:** Accepted (revisit after first eval — `TODO(arbiter-v2)`)
- **Date:** 2026-06-10
- **Deciders:** Project leads
- **Consulted:** —
- **Informed:** Implementation team

## Context

The specialist ↔ Verifier challenge loop is the system's core conflict-resolution mechanism (see [06 — Verification Protocol](../software/06-verification-protocol.md)). The loop is bounded by `max_verification_rounds_per_claim`. When the cap is hit, or when the loop detector observes the same finding repeating across rounds, the dispute escalates to an arbiter for resolution.

The positioning rule in [13 — Legal Positioning](../compliance/13-legal-positioning.md) says the user must never see an unchecked legal claim. The governance rules in [01 — Agentic System](../software/01-agentic-system.md) cap recursion at 2, which rules out a separate arbiter agent that could itself escalate.

## Decision drivers

| Driver | Weight | Notes |
|---|---|---|
| Positioning rule | binding | An unverified claim must not reach the user. |
| Recursion cap | binding | Recursion depth ≤ 2; no arbiter-of-arbiters. |
| Honest degradation | high | The system surfaces what it could not verify, rather than hiding it. |
| Track 3 "conflict resolution" criterion | high | The arbiter is the named resolution mechanism. |
| Simplicity for v1 | high | Hackathon timeline favors a rule that does not need its own training/calibration. |

## Considered options

### Option 1 — Majority wins

The specialist gets two attempts; if the Verifier disagrees twice, a third opinion (Verifier re-run with a fresh context) breaks the tie.

**Pros**

- Tries to recover the claim rather than dropping it.

**Cons**

- A third opinion that uses the same model and corpus is unlikely to be independent in the way the rule's name implies.
- Pushes cost upward without clear quality gain.
- The "winner" is still potentially an unchecked claim, in violation of the positioning rule.

### Option 2 — Trust the specialist after N rounds

After the round cap, accept the specialist's most recent revision.

**Pros**

- Maximizes claim retention.

**Cons**

- Directly violates the positioning rule: an unverified claim would reach the user.
- Creates an incentive against thorough verification: a tactful specialist can run out the clock.

### Option 3 — Dedicated arbiter agent

A new agent kind that adjudicates substantively on disputed claims.

**Pros**

- Could in principle handle nuance the deterministic rule cannot.

**Cons**

- Adds a recursion level we have ruled out at the governance layer.
- Adds an agent kind that needs its own prompt, tests, and observability surface.
- Substantive arbitration on Philippine legal questions is itself a referral-to-counsel concern; the system should not be in that business.

### Option 4 — Drop the disputed claim and flag it

The CEO is the arbiter. The rule is fixed: drop the claim, mark it `dropped_by_arbiter` in the verification trace, surface it in the case summary's gaps list, and continue. If the dropped claim was the only claim for its issue, the issue resolves as `escalated` and the case summary explains the gap at the issue level.

**Pros**

- Aligns with the positioning rule: nothing unchecked reaches the user.
- Aligns with the access-to-justice mission: a gap honestly surfaced is more useful to the user (and to a lawyer at PAO or IBP) than a confident guess.
- Simple to implement and explain.
- Bounded cost: no extra round, no extra agent.

**Cons**

- A claim that was one revision away from sign-off is lost.
- The drop rate is a sensitive metric — too aggressive a rule may erode the system's perceived value. Mitigated by the eval harness reporting `arbiter_drop_rate` and `correction_rate` together.

## Decision

**Adopt Option 4 — drop-and-flag, with the CEO as arbiter.** The rule is deterministic; the CEO does not adjudicate substance. The dropped claim is preserved in the verification trace for transparency and replay. The eval harness in [11 — Eval Harness](../evaluation/11-eval-harness.md) reports `arbiter_drop_rate`, `correction_rate`, and `mean_rounds_per_claim` so we can detect if the rule is too aggressive.

`TODO(arbiter-v2)` — revisit after the first full eval run. Candidate v2 designs include allowing the Verifier a second-opinion retrieval before drop, or relaxing `max_verification_rounds` for specific finding kinds (e.g., `quote_paraphrased` is more recoverable than `citation_unresolved`). No v2 change ships without an eval-supported case.

## Consequences

### Positive

- Positioning rule holds at the system boundary, regardless of how the dispute went.
- Simple, predictable, instrumented.
- The case summary's gaps list is part of the value proposition (it tells the user exactly what to ask a lawyer).

### Negative

- A small number of recoverable claims will be lost. We will see how many in the first eval and decide whether v2 is worth the complexity.

### Neutral

- The arbiter rule is a runtime behavior, not a structural choice; a richer rule can be added without touching schemas or topology.

## Related

- [06 — Verification Protocol](../software/06-verification-protocol.md) — the loop and escalation triggers.
- [13 — Legal Positioning](../compliance/13-legal-positioning.md) — the rule the arbiter exists to preserve.
- [11 — Eval Harness](../evaluation/11-eval-harness.md) — the metrics that gate `TODO(arbiter-v2)`.
- [01 — Agentic System](../software/01-agentic-system.md) — recursion cap and governance.
