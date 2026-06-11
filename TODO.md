# TODO — Batas Swarm implementation & deployment

Status snapshot (2026-06-10): Intake and Triage work end-to-end against Qwen Cloud
(catalog-first routing, agent generation + validation, out-of-scope terminal,
prototype chat UI with mock auth). Everything downstream of the
`SPECIALIST_PHASE_STUB` seam in `apps/orchestrator/routers/inquiry.py`, all
durable infrastructure clients, the corpus, the eval harness, and the cloud
deployment layer are not started. Groups are ordered roughly by dependency.

---

## 1. Corpus & RAG pipeline (docs/software/07)

Blocks specialists, the verifier, and the eval harness — nothing grounded works without it.

- [ ] Source fetch scripts for the v1 corpus (Labor Code provisions, consumer-protection statutes, curated jurisprudence summaries)
- [ ] Parse/clean and **chunk-by-provision** step producing the Chunk JSON schema (id, citation, text, `text_hash`, provenance)
- [ ] Embedding step (Qwen embedding model) + vector index in Tablestore
- [ ] Provision graph (cross-references between chunks)
- [ ] Corpus versioning: immutable versioned publishes, version stamped on every output footer
- [ ] **OSS-backed corpus chunk writer** — this is the designated proof-of-deployment file (`TODO(proof-file)` in doc 08); pin its path and link it from the README
- [ ] Pre-publish smoke eval (retrieval sanity over a publish candidate)
- [ ] Operator workflow doc/runbook for re-publishing the corpus

## 2. Tools, sandbox & MCP (docs/software/04, ADR 0005)

- [ ] Implement the predefined tools behind the registry in `agents/tools.py`: `statute.search`, `statute.fetch`, `citation.lookup`, `compute.separation_pay`, `compute.prescriptive_deadline` (+ remaining `compute.*`: 13th-month pay, money claims)
- [ ] `ToolCall` / `ToolResult` envelopes with timeout, limits, and structured errors
- [ ] In-process tool handlers for dev; Function Compute handlers for prod (per doc 08 environments)
- [ ] `code.exec_python` sandbox (timeout, memory, no egress, RAM-role scoping) — internal-only path
- [ ] Retrieval MCP server and Compute MCP server exposing the same tools externally
- [ ] Wrap closed-form `compute.*` tools as Qwen Cloud Skills where supported (`TODO(skills-verification)`)
- [ ] Tool-run observability events (one log event + span per run)

## 3. Specialist work phase (docs/software/01, 05)

Replaces `SPECIALIST_PHASE_STUB` in `routers/inquiry.py`.

- [ ] Specialist agent runtime: instantiate from a catalog `AgentDefinition` (system prompt, tool grants, tier, permission scope)
- [ ] Grounded answering loop: retrieve via `statute.search`/`fetch`, compute via `compute.*`, emit **claims** in the doc 06 claim format (legal claims with `text_hash`, computation claims with inputs/derivation)
- [ ] Per-issue budget enforcement (token/tool-call/round budgets from doc 05)
- [ ] Phase state machine completion: `SpecialistWork → Verification → Synthesis → Done`, plus `Failed` and degraded-`Synthesis` off-paths and the doc 05 transition matrix
- [ ] Parallel issue execution (two issues in the demo scenario run concurrently)

## 4. Verification loop (docs/software/06, ADR 0006)

The Track 3 centerpiece — the demo video script depends on showing a real two-round correction.

- [ ] Citation Verifier agent: independent re-retrieval, quoted-text check against `text_hash`, computation re-derivation via the sandboxed calculator
- [ ] Challenge-and-revise loop with round mechanics and bounded rounds; finding kinds (`citation_not_found`, `quote_mismatch`, `computation_inputs_mismatch`, …)
- [ ] Deterministic **drop-and-flag arbiter rule** on deadlock (dropped claims become "flagged for counsel" lines)
- [ ] Verification trace persistence (becomes `verification_traces` ledger rows) and trace surfacing in the UI
- [ ] Tone pass over Synthesizer drafts (adversarial advice-language check)

## 5. Synthesis & positioning (docs/software/05, compliance/13)

- [ ] Synthesizer agent: assemble verified findings into the plain-language answer **in the user's register** (EN/FIL/Taglish)
- [ ] Lawyer-ready English case summary as a downloadable artifact (OSS-stored)
- [ ] Referral block logic (PAO / IBP / DOLE SEnA / DTI selection by issue type and region)
- [ ] Runtime-stamped output template: heading disclaimer, citations, "verify with counsel" labels on computations, referral block, footer disclaimer with corpus version + date — the template is code, not model output
- [ ] Degraded-synthesis output for partially verified sessions (honest gaps + referral)

## 6. Communication bus & dispatcher (docs/software/02, ADR 0008)

Can land after a direct-call v1 of phases 3–5 if time is short, but needed for the architecture story.

- [ ] RocketMQ producer/consumer in the orchestrator (`rocketmq-clients` against the gRPC proxy; compose stack already runs the broker)
- [ ] `MessageEnvelope v1` + payload schemas (`triage.issue`, `specialist.claim`, `verifier.challenge`, `verifier.signoff`, `synth.draft/final`, `session.budget`, `session.governance`)
- [ ] Topic layout, bootstrap phase, and the steady-state **Dispatcher** (deterministic routing code, not a model agent)
- [ ] At-least-once delivery handling: idempotency keyed by `message_id`, dedup sets in working memory

## 7. Shared memory & persistence (docs/software/03, ADR 0004)

- [ ] Redis client wiring (`REDIS_URL` is already injected by compose; `config.py` currently ignores it): session blackboard hashes, idempotency sets, budget counters, TTLs
- [ ] Swap the in-memory `SessionStore` (`sessions.py`) to Redis-backed
- [ ] Tablestore durable ledger: `session_records`, `issue_ledger` (with the doc 03 concurrency rule), `agent_catalog`, `verification_traces`, `message_log`
- [ ] Persist the role catalog (`agents/catalog.py`) to the `agent_catalog` table — required for the self-optimizing-catalog story to survive restarts
- [ ] OSS client for artifacts (case summaries, transcripts) under env prefixes (`dev/`, `prod/`)
- [ ] Retention rules and PII posture from docs 03/09

## 8. Web UI & API (prototype exists in `static/`)

- [ ] Phase indicator driven by lifecycle state (demo beat at 0:15)
- [ ] **Live swarm visualization** for the demo: catalog lookup/generation animation, claim/challenge/signoff dialogue, verification-trace diff rendering (doc 10 "Demo-time swarm visualization" — the video cannot be recorded without this)
- [ ] Case-summary download surface + persistent disclaimer and "Consult a lawyer" CTA (doc 13 UI layer)
- [ ] Verification-trace viewer (transparency story)
- [ ] Decide auth posture for the deployed demo (current signin/signup is local-only mock)
- [ ] SSE/WebSocket streaming of phase progress (turns currently block until the phase finishes)

## 9. Observability (docs/cloud/10)

- [ ] Structured logging with the doc 10 event vocabulary and core fields (`session_id` join key) — SLS in prod, stdout in dev
- [ ] Tracing spans per agent step and tool run (ARMS-compatible)
- [ ] Application metrics: cost per inquiry, tokens per phase, verification rounds, catalog hit rate
- [ ] Operator + swarm-health dashboards; eval dashboard per run
- [ ] Cost observability + alerts at lowest thresholds (ADR 0007 daily ceiling)

## 10. Eval harness & dataset (docs/evaluation/11, `data/`)

- [ ] Author the ~90-item eval set in the doc 11 item schema (labor + consumer + out-of-scope + tool-injection items), with gold citations and computations
- [ ] Harness runner for the three configurations: (a) single Qwen agent w/ same corpus+tools, (b) swarm without Verifier, (c) full swarm — tiers pinned per session for replayability
- [ ] Scoring: citation accuracy, issue-spotting recall, computation correctness; secondary cost/latency/positioning-compliance; diagnostic swarm metrics
- [ ] Replay from ledger + ablation hooks
- [ ] Report generation → benchmark table for README and the demo closing card

## 11. Deployment layer (docs/cloud/08, 09; `devops/`)

Local dev stack (compose: app + Redis + RocketMQ) exists; everything cloud-side is not started.

- [ ] IaC skeleton (Terraform) shared by `dev`/`prod` with env-scoped variables, in `devops/`
- [ ] VPC + subnet layout per doc 09; single account, per-env VPCs, tag-based RAM policies (`env=dev|prod`)
- [ ] SAE deployment of the orchestrator (image build/push to ACR, scaling posture from doc 08)
- [ ] Provision pay-per-use services: Tair serverless KV, ApsaraMQ for RocketMQ, Tablestore (ledger + vector index), OSS buckets/prefixes, API Gateway
- [ ] Function Compute deployment for tool/sandbox handlers and MCP servers
- [ ] RAM roles per component (least privilege per doc 09) and KMS-backed secrets (`DASHSCOPE_API_KEY` etc. — no secrets in images; `.env` stays dev-only)
- [ ] Egress policy (orchestrator → Qwen Cloud only; sandbox no-egress)
- [ ] SLS/CloudMonitor/ARMS wiring + cost alerts
- [ ] Pin Qwen model ids for the `high`/`mid`/`fast` tiers in runtime config (doc 08 "decided" mapping)
- [ ] Smoke-test the full prod path end-to-end before the eval run and recording

## 12. Submission artifacts (docs/compliance/12)

- [ ] `LICENSE` file (MIT) + repo About section; make repo public (`TODO(repo-public)`)
- [ ] Render architecture diagrams (00 overview, 08 topology, 10 span tree) to PNG/SVG and link from README
- [ ] README "Proof of Alibaba Cloud deployment" section linking the OSS corpus-writer file (resolves `TODO(proof-file)`)
- [ ] README text description + benchmark numbers from the eval run
- [ ] Record the sub-3-minute demo video per the doc 12 outline (needs §8 visualization + §10 numbers; resolve `TODO(video-rendering)`: environment, Taglish subtitles, closing-card data source)
- [ ] Submission form: Track 3 identification, repo link, video link
