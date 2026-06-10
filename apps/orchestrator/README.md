# Orchestrator

FastAPI app hosting the Batas Swarm orchestrator runtime (docs/software/01,
05) and a prototype chat UI. Currently implements the Intake phase only;
triage onward is a stub seam in `routers/inquiry.py`.

## Run locally

```sh
cp .env.example .env   # then set DASHSCOPE_API_KEY
uv run fastapi dev main.py
```

Open http://localhost:8000 — sign up (local-only mock auth), then chat. The
chat UI drives `POST /inquiry` / `POST /inquiry/{session_id}/turns`.

## Layout

- `config.py` — runtime config (model tier mapping lives here, not in code)
- `llm.py` — shared Qwen Cloud client: tier resolution, retries, token usage
- `schemas.py` — lifecycle phases, `IntakePacket` (intake.v1)
- `sessions.py` — in-memory session store (swap for Redis/Tablestore later)
- `agents/intake.py` — Intake Interviewer: preamble blocks, checklist
  sufficiency, structured JSON turns
- `routers/inquiry.py` — inquiry API; `_run_turn` is where triage plugs in
