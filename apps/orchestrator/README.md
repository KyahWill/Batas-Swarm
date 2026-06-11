# Orchestrator

FastAPI app hosting the Batas Swarm orchestrator runtime (docs/software/01,
05) and a prototype chat UI. Implements Intake and Triage (decomposition,
catalog-first routing, agent generation, out-of-scope terminal); specialist
work onward is a stub seam in `routers/inquiry.py`.

## Run locally

```sh
cp .env.example .env   # then set DASHSCOPE_API_KEY
uv run fastapi dev main.py
```

Open http://localhost:8000 and start chatting — no account or sign-up
(anonymous sessions, doc 09). The chat UI drives `POST /inquiry` /
`POST /inquiry/{session_id}/turns`.

## Run the dev stack (Docker)

From the repo root, `docker compose up -d` brings up the doc 08 dev
environment: this app plus Redis (working memory) and Apache RocketMQ
(namesrv + broker with the gRPC proxy on 8081). The app container reads
secrets from this directory's `.env` at runtime; nothing is baked into the
image.

Behind a TLS-intercepting proxy (Zscaler), the image build needs the proxy's
root CA in `certs/` first (gitignored):

```sh
security find-certificate -a -c Zscaler -p \
  /Library/Keychains/System.keychain > certs/zscaler.crt
```

To run the app on the host against the dockerized broker, add
`127.0.0.1 rocketmq-broker` to `/etc/hosts` (the broker advertises its
compose service name; see `devops/rocketmq/broker.conf`).

## Layout

- `config.py` — runtime config (model tier mapping lives here, not in code)
- `llm.py` — shared Qwen Cloud client: tier resolution, retries, token usage
- `schemas.py` — lifecycle phases, `IntakePacket` (intake.v1)
- `sessions.py` — in-memory session store (swap for Redis/Tablestore later)
- `agents/preambles.py` — non-editable preamble blocks shared by all agents
- `agents/intake.py` — Intake Interviewer: checklist sufficiency,
  structured JSON turns
- `agents/ceo.py` — CEO/Triage: issue decomposition, catalog-first routing,
  budget gate, out-of-scope terminal
- `agents/catalog.py` / `agents/seeds.py` — role catalog with the two
  seeded domain specialists (in-memory; Tablestore later)
- `agents/generator.py` — Agent Generator + the deterministic validation
  pass; registers accepted definitions in the catalog
- `agents/tools.py` — tool registry (names only; execution comes with the
  specialist phase)
- `routers/inquiry.py` — inquiry API; specialist work plugs in at the
  `SPECIALIST_PHASE_STUB` branch of `_run_turn`
