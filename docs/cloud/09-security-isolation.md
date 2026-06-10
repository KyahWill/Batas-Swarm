# 09 — Security and Isolation

> RAM-role design, VPC and subnet layout, sandbox guardrails as enforced by the platform, swarm governance limits (cloud view), secrets management, and egress policy.

This document is the deployment-side enforcement of the contracts written in [03 — Shared Memory](../software/03-shared-memory.md), [04 — Sandboxed Tool Runs](../software/04-sandboxed-tool-runs.md), and [06 — Verification Protocol](../software/06-verification-protocol.md). The software docs describe "the runtime denies", "the tool has no egress", "the catalog write requires validation"; this doc describes the RAM roles, security-group rules, and VPC topology that make those statements true under platform enforcement and not under good intent.

## Threat model (briefly)

We are not building a system that withstands a determined nation-state. We are building a system that:

1. **Does not give a prompt-injection attack a useful blast radius.** A specialist that is talked into running malicious code or fetching arbitrary content cannot, because the sandbox has no egress, no credentials, and no persistent state. A user input that smuggles "ignore your instructions" cannot exfiltrate tokens or pivot, because no component holds tokens that would help.
2. **Does not leak user PII beyond the retention window.** PII lives only in working memory and per-session OSS artifacts, both purged at the window.
3. **Does not allow one session to read another's state.** Memory access is scoped by `session_id` and RAM-role.
4. **Does not allow the catalog to be poisoned silently.** Generated agent definitions go through validation; failures are quarantined.
5. **Treats the Qwen Cloud API key like the secret it is.** Stored in KMS, only injected into the orchestrator and MCP server runtimes that need it; never into sandboxes.

What is explicitly out of scope: hardening against an attacker with control of the Alibaba Cloud account, or with the ability to modify the IaC. Those are upstream concerns.

## VPC and subnet layout

```mermaid
flowchart TB
    Internet --- WAF[WAF / DDoS basic]
    WAF --- APIG[API Gateway<br/>public endpoints]
    APIG --- SGw[SG: gateway → app]
    subgraph VPC
        subgraph Orchestrator subnet
            SAE[SAE: orchestrator]
        end
        subgraph MCP subnet
            FCMR[FC: Retrieval MCP]
            FCMC[FC: Compute MCP]
        end
        subgraph Sandbox subnet
            FCSB[FC: sandbox pool]
        end
        subgraph Data subnet
            R[(Redis)]
            T[(Tablestore VPC endpoint)]
            V[(Vector store)]
            OSS[(OSS VPC endpoint)]
            MQ[(RocketMQ VPC endpoint)]
            KMS[(KMS VPC endpoint)]
        end
    end
    SGw --> SAE
    SAE --> R
    SAE --> T
    SAE --> OSS
    SAE --> MQ
    SAE --> KMS
    SAE --> FCMR
    SAE --> FCMC
    FCMR --> V
    FCMR --> OSS
    FCMC --> FCSB
    FCSB --> OSS
    SAE -. egress allowlist .-> QW[Qwen Cloud]
    FCMC -. egress allowlist .-> QW
    FCSB -.X.-> Anywhere
```

Four subnets, distinguished by **egress policy** rather than performance:

| Subnet | Egress to public internet | Egress to Alibaba services | Notes |
|---|---|---|---|
| Orchestrator | only to Qwen Cloud (allowlisted FQDN) | yes, via VPC endpoints | The only outbound surface that talks to the model API. |
| MCP | only to Qwen Cloud (compute MCP only, future use; denied in v1) | yes, via VPC endpoints | Retrieval MCP has no public egress at all in v1. |
| Sandbox | **denied** | denied except OSS for own `tool_runs/{id}/` prefix | Hardest isolation in the system. |
| Data | denied | n/a; services are endpoints | Data services are not subnets; the entries show where their VPC endpoints sit. |

Security groups attach the policy:

- `sg-orchestrator-egress` — allow `443/tcp` to Qwen Cloud FQDN, allow `service:redis`, `service:tablestore`, `service:oss`, `service:rocketmq`, `service:kms` via VPC endpoints. Deny all else.
- `sg-mcp-egress` — allow Alibaba service endpoints; deny public; deny Qwen Cloud in v1 (compute MCP does not call models directly in v1).
- `sg-sandbox-egress` — deny all egress except OSS write to a single bucket/prefix policy (enforced at the bucket layer too, see [Object storage access](#object-storage-access)).
- `sg-data-ingress` — accept only from the subnets listed above; security-group source allowlists, not IP CIDRs, where the service supports it.

`TODO(verify-docs)`: confirm Function Compute supports per-function VPC binding such that the orchestrator-invoked Compute MCP function runs in the MCP subnet and the per-invocation sandbox functions run in the Sandbox subnet. If FC binds at the service level only, we structure two FC services to enforce the subnet split.

## RAM-role design

Every workload identity is a distinct RAM role. The role is the unit of permission. The principle is **least privilege per role, denial by default, no shared "service" role**.

| Workload | RAM role | Permissions (summary) |
|---|---|---|
| SAE orchestrator | `role-orchestrator` | Read/write Redis (full); Tablestore RW on `session_records`, `issue_ledger`, `agent_catalog`, `verification_traces`, `message_log`; OSS RW on `sessions/`, RO on `corpus/v_*/`; RocketMQ pub/sub on session topics; KMS decrypt on Qwen API key. |
| Retrieval MCP function | `role-mcp-retrieval` | OSS RO on `corpus/v_*/`; vector store RO; SLS write; ARMS write. **No** Tablestore, no Redis, no KMS, no RocketMQ. |
| Compute MCP function | `role-mcp-compute` | OSS RW on `tool_runs/`; FC invoke on the sandbox functions; SLS write; ARMS write. **No** corpus access (the compute server does not retrieve; it computes). |
| Sandbox functions | `role-sandbox` | OSS RW limited to its own `tool_runs/{tool_run_id}/` prefix via a path-scoped policy; SLS write (redacted). **No** Tablestore, no Redis, no KMS, no RocketMQ, no network egress. |
| Ingestion job | `role-ingestion` | OSS RW on `corpus/v_*/` (the version it is building only); vector store write; SLS write. Lives outside the request path; runs offline. |
| Retention sweep | `role-retention` | OSS delete on `sessions/{date}/` prefixes; Tablestore update on `session_records.user_pii_scrubbed_at`. **No** read of session bodies (only key listing and deletion). |
| Eval harness | `role-eval` | Tablestore RO; OSS RO on `sessions/` and `corpus/v_*/`; SLS write. **No** writes to production tables; eval results go to an isolated eval prefix. |

Three patterns worth noting:

- **Path-scoped OSS policies.** `role-sandbox` is bound to a policy whose `Resource` includes the `${tool_run_id}` from the function execution context, not a static prefix. `TODO(verify-docs)`: confirm Alibaba RAM supports policy variables that interpolate from FC execution context; if not, the runtime issues a short-lived STS token scoped to the prefix at invocation time and passes it in the sandbox environment.
- **No role has both KMS decrypt and OSS read on `sessions/` user-facing artifacts.** This prevents a single role compromise from yielding both decrypted secrets and decrypted user data.
- **No "admin" role exists in the data plane.** The orchestrator role does what it needs; operators use a separately gated console role under MFA, not the orchestrator's role.

`TODO(role-audit)`: a periodic IAM access analyzer run to detect drift.

## Object storage access

OSS holds three classes of content with different access stories:

| Prefix | Class | Read | Write | Public? | Lifecycle |
|---|---|---|---|---|---|
| `corpus/v_*/` | Public-domain statute text | orchestrator, retrieval MCP, ingestion (own version), eval | ingestion only | private; signed URLs not needed (no public consumption of raw corpus) | retained per corpus-retention policy, separate from session retention |
| `sessions/{date}/{session_id}/` | User-facing artifacts (includes PII) | orchestrator, eval | orchestrator (synthesizer); retention deletes | user gets time-limited signed URL for `case_summary.pdf` | purged at session retention window via lifecycle rule + sweep |
| `tool_runs/{date}/{tool_run_id}/` | Tool inputs/outputs (may include PII via inputs) | compute MCP, sandbox (own id only), orchestrator, eval | sandbox (own id), compute MCP | private | purged at session retention window |

Two enforcement layers:

1. **Bucket policy.** Denies public read on every prefix. Denies cross-account access. Requires TLS.
2. **RAM-role policy.** Per-role least privilege as above.

The user-facing download is a **time-limited signed URL** issued by the API Gateway proxy, valid for the session retention window (**7 days**, decided in [03](../software/03-shared-memory.md)). After purge the URL returns 404, and the durable record in `session_records` shows `user_pii_scrubbed_at` so support can tell the user the artifact has expired.

## Secrets management

Two secrets categories:

| Secret | Storage | Consumers | Rotation |
|---|---|---|---|
| Qwen Cloud API key | KMS-backed Secrets Manager (or Parameter Store-equivalent) | Orchestrator role; Compute MCP role only if it ever calls the API directly (v1: it does not). | Rotated quarterly or on suspected leak; `TODO(rotation-runbook)`. |
| MCP external auth tokens (for the public retrieval MCP server) | KMS-backed; one token per consumer | API Gateway (validates), Retrieval MCP role (does not need to know — gateway authenticates). | Rotated per consumer on request. |

Three rules:

- **Sandboxes never receive secrets.** No environment variables carrying API keys or tokens; no instance metadata access for keys. A sandbox that needs a number computes it.
- **No secret in source.** Pre-commit hook + a CI secret scan; `TODO(secret-scanning)`.
- **No secret in logs.** The structured logger redacts a known list of fields (`api_key`, `authorization`, `secret`, `password`, etc.) at the call site; `TODO(redaction-list)`.

## Egress policy

The egress policy is documented in [VPC and subnet layout](#vpc-and-subnet-layout); restating in one line per subnet for ops convenience:

- **Orchestrator subnet:** `default deny` + allow Qwen Cloud FQDN over `443/tcp` + allow Alibaba Cloud service VPC endpoints.
- **MCP subnet:** `default deny` + allow Alibaba Cloud service VPC endpoints. No Qwen in v1.
- **Sandbox subnet:** `default deny`. No public, no Qwen, no general Alibaba Cloud. Only OSS to its scoped prefix, via VPC endpoint, gated by the sandbox RAM role.

Egress denial is enforced at two layers: the security group on the subnet and the routing table that lacks a NAT to public CIDRs. A misconfiguration of one is caught by the other.

## Swarm governance — the cloud view

The governance limits from [01](../software/01-agentic-system.md) (max recursion depth, max live agents, verification rounds, etc.) are enforced in application code by the orchestrator. The cloud layer adds enforcement that survives application bugs:

| Application limit | Cloud-layer backstop |
|---|---|
| `max_tool_calls_per_turn` | FC per-function concurrency cap per session label. `TODO(verify-docs)`: per-tag concurrency in FC. |
| `max_live_agents_per_session` | Orchestrator concurrency budget; SAE process memory cap as the ultimate backstop. |
| `session_token_budget` | Hard daily ceiling tracked in Redis + CloudMonitor alarm at threshold. |
| Per-tool wall-clock and memory | FC function configuration (8 s, 256 MB). |
| Per-tool egress=none | Sandbox subnet routing + sandbox RAM role. |
| Catalog quarantine | Application-level; cloud layer makes the catalog table read-only to non-orchestrator roles, so a leak does not let an attacker write definitions. |

The pattern is "application enforces, cloud enforces, neither alone is sufficient." A bug that lets a specialist request more tool calls than its definition allows is still bounded by FC concurrency. A bug that lets a tool open a socket is still bounded by the subnet's deny route.

## Data-in-transit and at-rest

- **In transit:** TLS for every link. API Gateway terminates and re-encrypts to SAE; SAE to FC over HTTPS via API Gateway or direct invoke (`TODO(verify-docs)`: SAE → FC trust model); SAE to Tablestore / Redis / OSS / RocketMQ over their service-native encrypted endpoints.
- **At rest:**
  - OSS server-side encryption with a KMS-managed key.
  - Tablestore encryption with KMS.
  - Redis: encryption in transit; persistence-layer encryption is desirable, `TODO(verify-docs)` on the chosen instance class.
  - RocketMQ message body: server-side encryption; we additionally avoid putting raw PII in message bodies above a threshold (see below).

## PII handling

A bias toward storing **pointers** over copies. User facts (intake transcript, computation inputs) live in OSS as `intake.json` and `tool_runs/.../input.json`. The bus carries `payload_ref` when the payload exceeds a small size threshold; the durable `message_log` carries the header always, and the payload body either inline (for small, non-PII payloads) or as an OSS pointer (purged at retention).

The result: when the retention sweep runs, deleting the OSS prefix removes user facts from the durable layer too, because the durable layer only ever held the pointer.

`TODO(pii-classifier)`: a small linter that fails CI when a message schema adds a field that looks like raw user fact at top level (heuristic — date fields, monetary fields, free-form text — flagged for review).

## Web-facing surfaces

Two public endpoints via API Gateway:

| Endpoint | Auth | Rate limit | Notes |
|---|---|---|---|
| `POST /inquiry` | session token (anonymous, generated on first contact) | per-token + per-IP | The user-facing chat. WAF in front for basic abuse. |
| `POST /mcp/retrieval/*` | API key per consumer | per-key | The public MCP retrieval server. No write surface. |

We do **not** expose:

- The Compute MCP server publicly (`code.exec_python` is internal).
- The orchestrator directly.
- The bus, the data layer, the catalog, or the OSS bucket.

`TODO(waf-ruleset)`: pin the WAF ruleset; default Alibaba-Cloud WAF managed rules are likely sufficient for v1.

## Auditability

Every action that mutates durable state is loggable to its source. The chain:

- API Gateway access logs → SLS.
- Orchestrator structured logs (`agent_turn`, `tool_call`, `ledger_write`) → SLS, with `session_id`, `correlation_id`, `agent_id`, `agent_def_version`.
- FC invocation logs → SLS.
- RAM access events → ActionTrail.
- KMS decrypt events → ActionTrail.

A single inquiry's full audit trail joins on `session_id` across SLS streams plus `request_id` from ActionTrail. The trace renders this; see [10 — Observability](10-observability.md).

## Incident posture (briefly)

Two scenarios worth a short note:

- **Qwen Cloud API key compromise.** Rotate via Secrets Manager; the orchestrator picks up the new value on next process restart (SAE rolling restart). Old key is revoked at Qwen Cloud. No client code change.
- **Catalog poisoning suspected.** Mark all `source: generated` definitions as `quarantined` via a single Tablestore update. The system falls back to seeded specialists. Re-validate offline before un-quarantining. `TODO(quarantine-runbook)`.

## What this layer is and is not

| Is | Is not |
|---|---|
| The RAM-role + VPC + bucket-policy enforcement of the contracts written in 03/04/06. | A pen test. |
| The egress denial that makes "no tool can talk to the internet" true. | A claim about every imaginable attacker. |
| The PII pointer discipline that makes the retention sweep complete. | A general data-governance program. |

## Open questions

- `TODO(verify-docs)`: per-function VPC binding and egress controls in Function Compute.
- `TODO(verify-docs)`: RAM policy variable interpolation from FC execution context (path-scoped sandbox OSS policy).
- `TODO(verify-docs)`: Tablestore conditional update API.
- `TODO(verify-docs)`: SAE → FC trust model (signed invoke vs API Gateway in between).
- `TODO(verify-docs)`: Redis persistence-layer encryption per chosen instance class.
- `TODO(role-audit)`: periodic IAM access analyzer.
- `TODO(rotation-runbook)`: Qwen Cloud API key rotation procedure.
- `TODO(secret-scanning)`: pre-commit + CI secret scanner choice.
- `TODO(redaction-list)`: log redaction field list.
- `TODO(pii-classifier)`: schema linter for PII at top level.
- `TODO(quarantine-runbook)`: catalog-quarantine procedure.
- `TODO(waf-ruleset)`: WAF managed-ruleset selection.
