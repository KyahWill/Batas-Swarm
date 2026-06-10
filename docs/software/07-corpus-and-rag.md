# 07 — Corpus and RAG

> Source selection and licensing posture, the ingestion pipeline, chunking strategy, the retrieval contract specialists and the Verifier call, provenance and the `text_hash` discipline that makes verification meaningful, corpus versioning, and the out-of-scope behavior.

If any document in this tree is "ground truth" for what the swarm can say, it is this one. The Verifier in [06](06-verification-protocol.md) checks claims against the corpus; the specialists in [01](01-agentic-system.md) are bound to retrieve from it; the positioning rule in [13](../compliance/13-legal-positioning.md) depends on every assertion having a corpus row to point at. The corpus is small, deep, immutable per version, and content-addressable.

## Scope

Two domains in v1, deliberately narrow:

1. **Labor law** — illegal dismissal (procedural and substantive due process), wages, 13th-month pay, separation pay, money claims.
2. **Consumer protection** — defective products, refunds, warranties.

Out of scope: criminal, family, tax, immigration, IP, corporate, election, special proceedings. The CEO returns the out-of-scope payload for any inquiry that does not decompose to in-scope issues (see [05](05-task-lifecycle.md) and [13](../compliance/13-legal-positioning.md)).

Specific statute names and RA numbers are placeholders throughout the docs and code, marked `TODO(corpus-verify)`. We pin them during ingestion; we do not invent them. The Labor Code, key DOLE issuances, and the Consumer Act are the anchors. `TODO(corpus-scope-final)`: produce the final list of in-scope documents before the first ingestion run.

## Sources and licensing

We use three categories of source, in order of preference:

| Source | Use | Licensing notes |
|---|---|---|
| **Official Gazette** (Philippines) | Primary source for statute text and presidential issuances. | Government publication; reproduction generally permitted with attribution. `TODO(corpus-licensing-og)`: confirm current OG terms before ingestion. |
| **LawPhil** | Primary cross-reference for consolidated texts and historical amendments. | Privately maintained; usage terms must be verified. **Pursuing terms confirmation in parallel with implementation.** `TODO(corpus-licensing-lawphil)`: obtain explicit written permission for programmatic ingestion and downstream redistribution of excerpts within the swarm's outputs. Fallback if not obtained in time: LawPhil is used only as an ingestion-operator review aid (humans disambiguate against it), with no LawPhil text redistributed by the system. |
| **Supreme Court E-Library** | Primary source for jurisprudence summaries informing how a provision is applied. | Government resource; access terms vary. **Pursuing terms confirmation in parallel with implementation.** `TODO(corpus-licensing-sc)`: confirm whether SC E-Library terms permit ingestion of decision summaries and quoted excerpts. Fallback if not obtained: operate without jurisprudence summaries (covered by `TODO(jurisprudence-handling)`). |

All three corpus-licensing items are tracked as work streams running parallel to implementation. Default-safe posture if any source's terms are not confirmed in time: ship that source as **operator-only review aid** (used during ingestion to disambiguate, not redistributed by the running system). The system-of-record we always ingest and index is the Official Gazette; LawPhil and SC E-Library text is additive once terms are confirmed.

### Why not "everything we can scrape"

Two reasons. First, the Verifier's value depends on the corpus being **complete enough** for in-scope domains that the Verifier's re-retrieval finds what a specialist relied on, and **focused enough** that the retrieval signal is not diluted. Second, a broader corpus enlarges the licensing surface for unclear benefit on a hackathon timeline.

## Corpus versioning

A corpus version is an immutable bundle. Every artifact related to a version sits under one OSS prefix (see [03](03-shared-memory.md)):

```
corpus/v{n}/
  raw/{source}/{document_id}.html
  cleaned/{document_id}.json
  chunks/{document_id}/{chunk_id}.json
  embeddings_manifest.json
  build_manifest.json
```

`build_manifest.json` records:

- Source URLs and retrieval timestamps.
- Cleaning/normalization rules version.
- Chunker version.
- Embedding model id and dimensionality.
- Index identifiers and shape.
- A SHA tree over all artifacts.

A session record (see [03](03-shared-memory.md)) stamps `corpus_version` at session start; all retrieval calls for that session pin to that version. This makes sessions reproducible months later and makes the eval harness in [11](../evaluation/11-eval-harness.md) well-defined under corpus changes.

New versions are additive prefixes, never in-place edits. Deprecating a version means we stop pointing new sessions at it; the old prefix can be retained for replay or purged according to a policy distinct from session retention.

## Ingestion pipeline

```mermaid
flowchart LR
    A[Source fetch<br/>Official Gazette etc] --> B[Raw archive<br/>OSS corpus/v_n/raw]
    B --> C[Parse + clean]
    C --> D[Cleaned canonical JSON<br/>OSS corpus/v_n/cleaned]
    D --> E[Chunk by provision]
    E --> F[Chunks JSON<br/>OSS corpus/v_n/chunks]
    F --> G[Embed]
    G --> H[Embedding manifest<br/>+ vector index build]
    F --> I[Provision graph<br/>citation network]
    I --> J[Build manifest write]
    H --> J
    J --> K[Smoke eval against checklist]
    K -->|pass| P[Publish v_n]
    K -->|fail| Q[Hold + operator review]
```

### Fetch

A scheduled or operator-triggered job pulls the source documents listed in the in-scope set. Raw bytes land in `corpus/v_n/raw/` with retrieval timestamps. We retain raw bytes so a re-clean is possible without re-fetching. `TODO(refresh-cadence)`: pin the refresh cadence — the Philippine statutes the corpus covers change rarely; jurisprudence and DOLE issuances change more often.

### Parse and clean

HTML/PDF to a canonical JSON. Each document has metadata: jurisdiction, issuing body, citation form, effective date, last amendment date, source URL. Body text is normalized: Unicode NFC, smart quotes folded, whitespace collapsed, page headers/footers removed, footnotes preserved out-of-line. Normalization rules are versioned in the cleaner; a corpus version stamps its cleaner version in the build manifest.

### Chunk by provision

Chunks are **provision-shaped**, not token-shaped. A chunk corresponds to one article, section, or subsection of the source — the unit a citation refers to. For long provisions, we sub-chunk by paragraph but never across provision boundaries.

```yaml
# Chunk JSON
chunk_id: ulid                          # stable per (corpus_version, document, provision, paragraph)
corpus_version: v3
document_id: ...
provision: "Art. ___"                   # TODO(corpus-verify)
sub_provision: "para 2"                 # nullable
domain: labor                           # one of: labor, consumer
topic_tags: [illegal_dismissal, twin_notice]
text: "<exact provision text>"
text_hash: sha256:...
char_offsets_in_document: [start, end]
prior_chunk_ref: ...                    # for stitching contiguous fetches
next_chunk_ref: ...
metadata:
  effective_date: ...
  last_amended: ...
  citation_strings: ["Art. ___", "Article ___ of the Labor Code"]
  source_url: ...
```

Three properties matter:

- **`text_hash` is the contract with the Verifier.** When `statute.search` or `statute.fetch` returns a chunk, the result envelope carries `text_hash`. The specialist's claim includes the same hash (see [02](02-communication.md) and [06](06-verification-protocol.md)). The Verifier re-fetches by `corpus_id` and confirms `text_hash`. A drift between the claim's hash and the corpus's hash is a `text_hash_mismatch` blocker. There is no way to claim corpus content without the hash, and the hash cannot be forged because the runtime stamps it from the corpus row.
- **`citation_strings` is the human-form anchor.** A specialist that emits a claim mentioning "Article ___" relies on `citation.lookup` (see [04](04-sandboxed-tool-runs.md)) to turn the string back into one or more chunks. We pre-index citation strings so the lookup is exact.
- **Boundaries follow legal structure, not token counts.** A chunk that splits an article across token boundaries would break the text-match check: the specialist's quoted text would land at a boundary the retriever might or might not return, and the Verifier would see an inconsistent slice. Provision-shaped chunks make `quoted_text` a substring of the exact same text on every retrieval.

### Embed

A single embedding model produces one vector per chunk. **Model: `text-embedding-v4` (Qwen-Embedding), $0.07 per M tokens.** Dimensionality is pinned at corpus build time and recorded in `embeddings_manifest.json`. `TODO(embedding-dims)`: pin the exact dimensionality against https://docs.qwencloud.com at first build.

### Provision graph

A small adjacency table connects chunks by intra-corpus citations: provision X cites provision Y, this DOLE issuance implements that Labor Code article. The Verifier uses this graph to detect `scope_violation` and `ambiguous_citation` more reliably than text matching alone.

### Smoke eval before publish

Before a new corpus version is published, the ingestion job runs a small checklist against the candidate version:

- For each known "anchor claim" (a hand-curated correct claim + citation), `statute.search` returns the right chunk in top-`k`.
- For each anchor claim, `statute.fetch` by `corpus_id` returns the expected `text_hash`.
- For each known "trick query" (an out-of-scope question or an ambiguous citation), retrieval surfaces no high-confidence hit.

Failures hold publication for operator review. Pass publishes the version and makes it eligible for new sessions. The smoke eval is a subset of the full eval harness in [11](../evaluation/11-eval-harness.md).

## Retrieval contract

Specialists and the Verifier consume the corpus through the retrieval MCP server (see [04](04-sandboxed-tool-runs.md)). Three tools:

### `statute.search`

Vector search constrained by the caller's `permission_scope.corpus_domains`.

```yaml
input:
  query: "twin notice rule dismissal"     # English or Taglish; normalized internally
  domain: labor                           # overridden by runtime to caller's scope
  topic_tags: [illegal_dismissal]         # optional
  k: 5
output:
  hits:
    - corpus_id: ...
      document_id: ...
      provision: "Art. ___"
      text_hash: sha256:...
      snippet: "..."                      # up to ~400 tokens
      score: 0.83
      citation_strings: [...]
```

Two implementation notes:

- **Query language handling.** The query is normalized to English with a lightweight prompt before embedding, because the corpus is in English. The original query is logged so the Verifier can re-run the same string. `TODO(query-normalization)`: pin whether normalization is a separate fast-tier model call or a deterministic phrase-table — strongly prefer the deterministic path for replayability.
- **Domain enforcement is outside the prompt.** The runtime substitutes the caller's `permission_scope.corpus_domains` regardless of what the caller passed; a Labor specialist cannot search consumer chunks even if asked. Defense in depth.

### `statute.fetch`

Direct fetch by `corpus_id` (or a list). Returns full chunk text, hash, neighbors via `prior_chunk_ref` / `next_chunk_ref`, and document metadata. Used when a specialist or the Verifier needs the exact provision text for `quoted_text` construction or verification.

### `citation.lookup`

Resolves citation strings ("Art. ___ of the Labor Code", "Section ___ of RA ___") to one or more chunks. Multiple matches are returned with specificity ranking; the Verifier uses the rank to detect ambiguous citations.

```yaml
input:
  citation: "Art. ___ of the Labor Code"
output:
  matches:
    - corpus_id: ...
      provision: "Art. ___"
      text_hash: sha256:...
      specificity: high | medium | low
      score: 0.94
```

### Why three tools and not one

A single "ask the corpus anything" tool would let the LLM smuggle citation-resolution into search semantics — the kind of failure mode that produces plausible-but-wrong cited rows. Splitting search (semantic), fetch (deterministic), and citation lookup (deterministic) forces the specialist to ground vague queries in concrete chunks and the Verifier to repeat each step independently.

## Provenance contract

Every retrieval result carries provenance. Every claim carries the provenance of its retrieval. Every verification trace carries both. The chain is:

```
corpus chunk → retrieval result → specialist tool_run → claim → verifier re-fetch → verification_trace
```

Each link includes `corpus_id`, `corpus_version`, `text_hash`. Breakage in any link fails verification, by design.

### What this rules out

- A specialist that "remembers" a Labor Code article from model pretraining cannot cite it; the claim has no `corpus_id` and `text_hash`, schema check fails.
- A specialist that hallucinates a `corpus_id` is caught by `citation_unresolved`.
- A specialist that quotes paraphrased text is caught by `quote_paraphrased` because the substring check against the canonical chunk fails.
- A specialist that copies a real `corpus_id` but pastes wrong text is caught by `text_hash_mismatch` (Verifier re-fetches and the hash differs).
- A corpus that drifts mid-session is ruled out by pinning `corpus_version` at session start.

## Out-of-scope behavior

Retrieval is the first line of defense for staying in scope, but the CEO's decomposition is the gate (see [05](05-task-lifecycle.md)).

| Mode | Behavior |
|---|---|
| Inquiry decomposes to in-scope issues only | Normal flow. |
| Inquiry decomposes partly to out-of-scope issues | In-scope issues proceed normally; out-of-scope issues are dropped at decomposition with the reason recorded on `issue_ledger`. Case summary surfaces them under "Open questions for counsel" with a referral note. |
| Inquiry decomposes only to out-of-scope issues | CEO emits the out-of-scope payload directly; no specialist is engaged; session terminates `done` with `out_of_scope: true`. |
| Inquiry's facts are ambiguous between in-scope and out-of-scope | Intake interviewer continues asking; if it cannot resolve within its sub-budget, defaults to out-of-scope. |

A specialist that, despite scope binding, attempts to retrieve from a domain it does not own is blocked at the runtime layer (domain substitution in `statute.search`) and would also be caught as `scope_violation` by the Verifier if a hand-built `statute.fetch` slipped through. Two layers, by intent.

## Replayability and the eval harness

The eval harness in [11](../evaluation/11-eval-harness.md) runs against a fixed `corpus_version`. Configurations (a), (b), and (c) — single agent, swarm without Verifier, full swarm — all use the same corpus, model tier mapping, and prompts. This is only meaningful because the corpus is immutable per version and every retrieval is reproducible from `corpus_version + query + permission_scope`.

When the corpus is updated, the eval is re-baselined: the harness records both the prior and new corpus version's headline numbers so quality regressions are attributable.

## Operator workflow

The ingestion pipeline is operator-driven, not user-driven. The operator workflow, briefly:

1. Compile the in-scope source list (`TODO(corpus-scope-final)`).
2. Run the fetch job. Review raw counts and any 4xx/5xx in the fetch log.
3. Run the cleaner. Spot-check a small sample of `cleaned/` JSONs against the original sources.
4. Run the chunker. Confirm chunk counts per document are in the expected order of magnitude.
5. Run embedding. Confirm `embeddings_manifest.json` records the right model id.
6. Run the smoke eval. Investigate any failures.
7. Publish `v_n`. New sessions begin pinning to it; in-flight sessions continue on their original pin.

`TODO(ingestion-runbook)`: a short operator runbook with the exact commands, separate from the design docs.

## What this layer is and is not

| Is | Is not |
|---|---|
| The contract for what the corpus contains, how it is chunked, and how it is queried. | A scraping or licensing strategy — the three `TODO(corpus-licensing-*)` work streams are run in parallel with implementation, not solved here. |
| The `text_hash` discipline that makes verification possible. | An ML retrieval research agenda — we choose a competent embedding model and move on. |
| The versioning model that makes sessions reproducible. | A general data-warehouse architecture. |

## Open questions

- `TODO(corpus-scope-final)`: final in-scope document list per domain.
- `TODO(corpus-licensing-og)` / `TODO(corpus-licensing-lawphil)` / `TODO(corpus-licensing-sc)`: confirmed terms for each source. Pursuing LawPhil and SC E-Library terms in parallel with implementation; fallback to operator-aid-only posture if not confirmed in time.
- `TODO(corpus-verify)`: concrete RA numbers, article numbers, section numbers across docs and code — pinned at ingestion.
- `TODO(embedding-dims)`: pin exact `text-embedding-v4` dimensionality at first corpus build.
- `TODO(query-normalization)`: deterministic vs LLM normalization for non-English queries.
- `TODO(refresh-cadence)`: corpus refresh cadence by document type.
- `TODO(jurisprudence-handling)`: whether to ingest jurisprudence summaries (interpretive value, larger licensing surface) or restrict v1 to statutes and DOLE/DTI issuances.
- `TODO(ingestion-runbook)`: operator runbook artifact.
