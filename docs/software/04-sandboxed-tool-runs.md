# 04 — Sandboxed Tool Runs

> The internal tool-calling contract, MCP server design, the predefined-tool catalog vs the arbitrary-code execution mode, the shared isolation model, limits, and observability.

This document covers everything an agent does that is not "produce text." Two execution modes share one isolation model:

- **Predefined tools** with explicit JSON schemas: statute search and fetch, computations, deadline math, citation lookup. These are the system's stable surface and are exposed as **MCP servers** so external agents and clients can use them.
- **Arbitrary per-task code execution** for one-off computations a specialist needs that are not pre-baked (rare, gated, and always wrapped in the same sandbox).

Both modes run on the same Function Compute substrate with the same RAM-role, timeout, memory, filesystem, and egress guardrails. The runtime cares about the schema and grants; the sandbox cares about isolation. They are separated cleanly so adding a new predefined tool does not change the isolation model and using arbitrary code does not bypass it.

## Why MCP is in scope

The hackathon's Innovation criterion names "custom skills, MCP integrations" explicitly. We treat MCP as the **boundary** between agents and tools rather than a side feature:

- Internal agents call tools through the MCP protocol against in-cluster MCP servers. The same protocol the demo uses is the protocol any external MCP client could use.
- An external MCP-compatible agent (Claude Desktop, any MCP-capable client) can point at the public MCP server and get the same statute retrieval and computations. That makes the tool surface a reusable artifact, not a private interface.
- **Qwen Cloud Skills** are evaluated as a complementary packaging of the same capabilities; the same handler code is registered both as MCP tools and as Qwen Cloud Skills where the platform supports it. See [Qwen Cloud Skills section](#qwen-cloud-skills) below and `TODO(skills-verification)`.

`TODO(skills-verification)`: confirm against https://docs.qwencloud.com and https://www.qwencloud.com/skills exactly which skill features map cleanly to the tool list below, and which require workarounds.

## The tool registry

The runtime keeps a single registry. Each entry is a stable identifier, a JSON Schema for input and output, the execution mode, the resource profile, and the egress policy. Specialist Agent Definitions reference tools by identifier in `tool_grants` (see [01](01-agentic-system.md)).

| Tool id | Mode | Egress | Used by | Purpose |
|---|---|---|---|---|
| `statute.search` | predefined | none | Specialists, Verifier | Vector search over the corpus, filtered by domain. |
| `statute.fetch` | predefined | none | Specialists, Verifier | Fetch the exact provision text by `corpus_id`. |
| `citation.lookup` | predefined | none | Verifier | Resolve a citation string (e.g., "Art. ___") to corpus rows; multiple matches surfaced. |
| `compute.separation_pay` | predefined | none | Labor Specialist, Verifier | Closed-form computation with versioned formula. |
| `compute.13th_month` | predefined | none | Labor Specialist, Verifier | Closed-form. |
| `compute.wage_differential` | predefined | none | Labor Specialist, Verifier | Closed-form. |
| `compute.prescriptive_deadline` | predefined | none | Specialists, Verifier | Date math from event date + statutory period. |
| `compute.refund_eligibility_window` | predefined | none | Consumer Specialist, Verifier | Date math + warranty rules. |
| `code.exec_python` | arbitrary | none | Specialists (rare) | Wrapped Python in a hardened sandbox. Strictly gated. |

Two principles:

- **No tool has egress in v1.** Every predefined tool reads only the corpus (immutable in OSS) or pure math. The `code.exec_python` sandbox has no network. This is enforced at the RAM role and the VPC level, not by the tool's source code; see [09 — Security and Isolation](../cloud/09-security-isolation.md).
- **Computation tools are versioned in their `formula_id`.** A claim records `formula_id: separation_pay.v1`; if we ship a v2, old verification traces remain reproducible. This is the foundation of replayable evaluation in [11](../evaluation/11-eval-harness.md).

## The tool contract

A tool call carries a typed input and produces a typed output. The wire format is JSON; the protocol is MCP. Every call also carries the caller's `agent_id`, `agent_def_version`, `session_id`, and the `correlation_id` of the message the call is in service of, so trace assembly works (see [10](../cloud/10-observability.md)).

```yaml
# ToolCall envelope
tool_run_id: 01J...
tool: statute.search
caller:
  agent_id: labor-specialist#3
  agent_def_version: 3
  session_id: 01J...
  correlation_id: 01J...
input:
  query: "twin notice rule dismissal"
  domain: labor
  k: 5
deadline_s: 8
```

```yaml
# ToolResult envelope
tool_run_id: 01J...
status: ok | error | timeout | denied
duration_ms: 412
output:
  hits:
    - corpus_id: ...
      document_id: ...
      provision: "Art. ___"      # TODO(corpus-verify)
      text_hash: ...
      snippet: "..."
      score: 0.83
error:                            # only on status != ok
  kind: schema_violation | grant_denied | sandbox_timeout | sandbox_oom | upstream_error
  detail: "..."
```

Three properties matter:

- **Grant check is the gate.** The runtime resolves the caller's `tool_grants` from the catalog before dispatch. A call to a tool not granted returns `status: denied` and is logged on `session.governance`. The agent's prompt has no influence on this; it is a runtime check.
- **`text_hash` is what makes verification possible.** Every `statute.search` and `statute.fetch` result carries the SHA of the exact text chunk in the corpus. The Verifier compares the specialist's quoted text against the source `text_hash`, not against a paraphrase the model produced. See [06 — Verification Protocol](06-verification-protocol.md) and [07 — Corpus and RAG](07-corpus-and-rag.md).
- **Inputs and outputs are persisted.** Every tool run writes `input.json` and `output.json` to `oss://.../tool_runs/{date}/{tool_run_id}/`. The persisted blob is referenced from the claim and the verification trace.

### Why agents do not see raw HTTP

Agents call MCP tools, not arbitrary URLs. There is no HTTP-fetch tool in v1, and there is no browser automation. The corpus is the only authoritative source, and it lives in OSS at a content-addressable path. This removes a large class of failure modes (hallucinated URLs, stale upstreams, prompt-injected redirects) and makes verification meaningful: every claim grounds in a hash the Verifier independently checked.

## MCP server design

Two MCP servers, both hosted on Function Compute with stable HTTPS endpoints behind API Gateway. Splitting them is about isolation and reuse, not load.

```mermaid
flowchart LR
    subgraph Internal [In-cluster agents]
        S[Specialist]
        V[Verifier]
    end
    subgraph External [External MCP clients]
        XC[Any MCP-capable client]
    end
    S --> MR[MCP Server: Retrieval<br/>statute.search / fetch<br/>citation.lookup]
    V --> MR
    XC --> MR
    S --> MC[MCP Server: Compute<br/>compute.*<br/>code.exec_python]
    V --> MC
    XC -.optional.-> MC
    MR --> VS[Vector store]
    MR --> OSS1[(OSS corpus)]
    MC --> FC[Function Compute sandbox pool]
```

### Retrieval MCP server

Stateless, read-only against the corpus and vector store. Tools: `statute.search`, `statute.fetch`, `citation.lookup`. Hosts the formula-versioned retrieval contract from [07](07-corpus-and-rag.md). This is the server we publish externally; the value to a third-party MCP client is "ground your Philippine labor/consumer-law claims against a versioned corpus."

### Compute MCP server

Stateful only insofar as each call provisions a fresh sandbox. Tools: `compute.*` (closed-form, fast) and `code.exec_python` (heavyweight, gated). Hosts the sandbox pool. We are conservative about external exposure here — `code.exec_python` is internal-only, and the closed-form `compute.*` tools are exposed externally with rate limits.

### MCP tool registration

Each tool is registered with the MCP server using:

- `name` (matches the tool registry id),
- `description` (terse, focused on inputs and outputs, not on legal advice — the LLM picking the tool should not be tempted by marketing copy),
- `inputSchema` (the exact JSON Schema in the registry),
- handler (the in-process or sandboxed implementation).

`TODO(mcp-version)`: pin the MCP spec version we target and confirm the chosen client SDKs interoperate.

## Predefined tools, in detail

### `statute.search`

Vector-search the corpus chunks. Inputs: `query`, `domain` (the runtime overrides this with the caller's `permission_scope.corpus_domains` regardless of what the caller asked — defense in depth), optional `topic_tags`, `k`. Output: hits with `corpus_id`, `document_id`, `provision`, `text_hash`, `snippet`, `score`. The snippet is bounded to a few hundred tokens; specialists that want the full provision call `statute.fetch`.

### `statute.fetch`

Look up a chunk or a contiguous range of chunks by `corpus_id`. Returns the full text plus the `text_hash` of each chunk and the document-level metadata. This is what specialists quote from when constructing a claim.

### `citation.lookup`

A specialist quotes "Art. ___ of the Labor Code" in prose; the Verifier turns that string into one or more `corpus_id`s. Multiple matches are returned ordered by specificity so the Verifier can detect ambiguous citations and challenge them.

### `compute.separation_pay`

```yaml
inputs:
  tenure_months: int             # required
  last_monthly_wage: number      # required, PHP
  cause_class: enum              # authorized | retrenchment | redundancy | closure_solvent | closure_insolvent | ...
  rounding_rule: enum            # statutory | half_month_for_six_months
output:
  formula_id: separation_pay.v1
  amount: number
  currency: PHP
  breakdown: [...]
```

The breakdown is the line-by-line arithmetic so the Verifier can re-derive without re-running the formula. `cause_class` enumerations are pinned to the corpus version; new causes are a corpus-version bump.

### `compute.prescriptive_deadline`

```yaml
inputs:
  event_date: date               # accrual date
  matter_kind: enum              # money_claims | illegal_dismissal | consumer_warranty | ...
output:
  formula_id: prescriptive_deadline.v1
  period_years: number
  deadline_date: date
  reference: { corpus_id: ..., provision: "Art. ___" }
```

The reference field connects the computation to the corpus provision that defines the period; the Verifier checks both the period value and the source attribution.

### Other `compute.*`

`compute.13th_month`, `compute.wage_differential`, `compute.refund_eligibility_window` follow the same shape: typed inputs, versioned `formula_id`, breakdown for re-derivation, optional `reference` to the corpus provision that anchors the formula.

## Arbitrary code: `code.exec_python`

Most computations the system needs are closed-form. We still document the arbitrary-code mode because Track 3 implementations are expected to handle situations the registry did not foresee, and because the demo benefits from showing the swarm gracefully extending itself.

### When it is used

A specialist invokes `code.exec_python` only when all of these hold:

1. The matter has a computation the registry does not cover (e.g., a multi-stage deduction the specialist needs to derive).
2. The specialist has `code.exec_python` in its `tool_grants` (most do not; the Labor and Consumer seeded specialists do).
3. The session is below `session_token_budget * 0.7` (governance — see [01](01-agentic-system.md)).

A specialist that wants to use it must produce the code as part of its turn, with a description of what it computes and what the expected output shape is. The Verifier independently inspects the code and re-runs the same inputs through a re-derivation it constructs from the corpus or from a `compute.*` registry tool when one fits, and compares.

### The sandbox

Identical guardrails to the closed-form sandbox:

| Limit | Default |
|---|---|
| Wall-clock timeout | 8 s |
| Memory | 256 MB |
| CPU | 1 vCPU |
| Filesystem | `/tmp` only, 64 MB, ephemeral |
| Network | none (egress denied at VPC) |
| Process count | 16 |
| Stdlib | full Python 3 stdlib |
| Third-party | a pinned, vetted allowlist: `decimal`, `python-dateutil`, `holidays-ph`. `TODO(allowlist-finalize)`. |
| Outputs | a single JSON document under `output_size_limit_kb: 64` |

The sandbox has no environment variables carrying secrets, no IAM credentials, no AccessKey. The RAM role attached to the Function Compute function is read-only to its own `tool_runs/{tool_run_id}/` prefix and nothing else. The full security story is in [09](../cloud/09-security-isolation.md).

### Why this is safe enough for the demo and v1

The hard rule is "no egress, no persistent state, no privileged access." An adversarially crafted prompt that talks a specialist into running malicious code can compute things in `/tmp` and produce a JSON output; it cannot exfiltrate, persist, or pivot. The Verifier still has to accept the output, and the Verifier independently re-derives. The blast radius of a successful attack is: one wrong number, surfaced as a flagged claim or dropped by the arbiter.

`TODO(adversarial-eval)`: include a small red-team set in [11](../evaluation/11-eval-harness.md) that tries prompt-injected code execution and checks that it either fails verification or hits the sandbox limits.

### Future use cases that need egress (web search, third-party APIs)

`code.exec_python` is kept in scope for v1 specifically because we expect future use cases — DuckDuckGo or other web search, third-party fact-lookup APIs, jurisprudence retrieval against external sources — to land here. **For v1, these stay out of scope and the sandbox keeps `egress: none`.** When we add them, the recommended pattern is **not** to loosen the `code.exec_python` egress (which would break the isolation argument above) but to introduce **new predefined tools** with tightly scoped egress allowlists:

| Future tool | Egress allowlist | Notes |
|---|---|---|
| `web.search` | DuckDuckGo HTML endpoint (or a chosen aggregator) only | Returns structured hit list; specialists never see raw HTML. |
| `web.fetch` | Allowlisted FQDNs only (e.g., official-source mirrors) | Content goes through the same `text_hash` provenance discipline as the corpus. |
| `jurisprudence.lookup` | SC E-Library mirror or licensed aggregator | If/when terms allow programmatic access. |

Each future tool would run as its own Function Compute function with its own VPC subnet (an additional "egress-allowed" subnet alongside the current sandbox subnet) and its own RAM role. `code.exec_python` itself remains egress-denied, because keeping the arbitrary-code path egress-free is the load-bearing security claim that makes the rest of the isolation model coherent. `TODO(web-egress-tools)`: spec the first such tool (likely `web.search`) when it is needed.

## Isolation model (shared by all modes)

```mermaid
flowchart TD
    A[Agent turn] --> R[Runtime: grant check]
    R -->|denied| D[session.governance log + return denied]
    R -->|granted| MCP[MCP call]
    MCP --> FC[Function Compute invocation]
    FC --> RAM[RAM role: per-tool, least-privilege]
    FC --> Net[VPC: egress=none for tool subnets]
    FC --> FS[Ephemeral /tmp only]
    FC --> T[Timeout / mem / CPU caps]
    FC --> Log[Stdout/stderr → SLS, redacted]
    FC --> Out[Output → tool_runs/{id}/output.json]
    Out --> R2[Runtime: schema validate + size check]
    R2 --> A
```

Five guarantees the isolation model gives us:

1. **One run cannot see another.** Each invocation gets its own ephemeral filesystem and process tree.
2. **No tool can talk to the internet.** RAM role + VPC egress deny + lack of credentials.
3. **No tool can talk to another component the runtime did not authorize.** The retrieval server's RAM role can read the corpus bucket and the vector store; nothing else. The compute server's RAM role can read its own `tool_runs/` prefix.
4. **A misbehaving tool cannot consume unbounded resources.** Function Compute enforces the timeout and memory caps directly.
5. **The runtime cannot be tricked into invoking the wrong handler.** Tool ids are not interpolated into a path; they are matched against the registry by exact id and dispatched explicitly.

## Limits, defaults, and how they degrade

| Limit | Default | Behavior when hit |
|---|---|---|
| Per-call timeout | 8 s | Result `status: timeout`; specialist receives error; counts toward `max_tool_calls_per_turn` but Verifier still runs and either retries or drops the claim. |
| Per-call memory | 256 MB | Result `status: error`, kind `sandbox_oom`. |
| Per-call output size | 64 KB | Result `status: error`, kind `schema_violation`. |
| `max_tool_calls_per_turn` | 6, per `AgentDefinition` | Runtime denies further calls; turn ends. |
| Session tool-run total | derived from session token budget | CEO degrades — see [01](01-agentic-system.md). |
| Retry on transient error | 2 with backoff | Runtime, not the agent, retries. Agent sees a single result. |

Degradation rule: a tool failure is honest. The specialist's claim that depended on it is either revised without the tool's output (if possible) or marked `unresolved` and surfaced through the Synthesizer's gaps list (see [13](../compliance/13-legal-positioning.md)).

## Observability of tool runs

Every tool run produces:

- A row in `message_log` (the MCP call and its result envelopes share `correlation_id` with the agent message).
- A pair of OSS blobs (`input.json`, `output.json`).
- SLS log lines with the runtime's pre-flight grant check result, the dispatch, and timing.
- An ARMS span linked to the parent agent-turn span (see [10](../cloud/10-observability.md)).

This is how the demo UI can show a specialist's claim, the `tool_run_id` it leaned on, and the Verifier's re-run of the same tool — three rows in the same trace.

## Qwen Cloud Skills

Treat skills as a **distribution channel** for the same handlers, not a parallel implementation. The plan:

1. Each closed-form `compute.*` tool's handler is wrapped in both an MCP registration and a Qwen Cloud Skill manifest. `TODO(skills-verification)`: confirm the manifest fields and signing model.
2. The retrieval MCP server is, in v1, **not** packaged as a skill — the corpus is part of our deployment and not currently designed to be embedded in a Qwen Cloud Skill artifact. Documented gap for the judges.
3. `code.exec_python` is not a skill; it is internal-only.

The eval harness records which path a tool call took (MCP vs skill) per [11](../evaluation/11-eval-harness.md). The Innovation criterion narrative in [12](../compliance/12-hackathon-mapping.md) cites the dual exposure.

## What this layer is and is not

| Is | Is not |
|---|---|
| The tool registry, schemas, and MCP exposure. | A general "Function Compute how-to" — see [08](../cloud/08-cloud-architecture.md). |
| The isolation contract. | The full RAM-role and VPC layout — see [09](../cloud/09-security-isolation.md). |
| The arbitrary-code escape hatch and its bounds. | A free-form code interpreter — code runs are gated, audited, and re-derived. |
| Versioning of computation formulas for replayability. | Versioning of the corpus — see [07](07-corpus-and-rag.md). |

## Open questions

- `TODO(skills-verification)`: which Qwen Cloud Skill features cleanly map to the tool list; pin manifest fields.
- `TODO(mcp-version)`: MCP spec version and SDK choices.
- `TODO(allowlist-finalize)`: third-party Python allowlist for `code.exec_python`.
- `TODO(rate-limits-external)`: rate-limit policy for the externally exposed retrieval MCP server.
- `TODO(adversarial-eval)`: red-team subset in the eval harness for prompt-injected code execution.
- `TODO(formula-coverage)`: confirm the closed-form formulas cover the labor and consumer matters in the corpus. `code.exec_python` is kept regardless ([Future use cases](#future-use-cases-that-need-egress-web-search-third-party-apis)).
- `TODO(web-egress-tools)`: spec the first egress-allowed predefined tool (likely `web.search`) when it is needed.
