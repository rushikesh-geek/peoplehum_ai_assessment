# LANTERN — AI-Powered Interactive Adventure

An original, data-driven implementation of the PeopleHum Technologies AI Game Master assessment. **LANTERN** pairs a two-stage local LLM pipeline (Ollama + `qwen3:4b`, or deterministic `MOCK_LLM=1`) with a strictly deterministic Python rule engine, centralized state-invariant checker, SQLite persistence, and an atmospheric literary interface with a live Developer Trace Console.

> [!IMPORTANT]
> **Missing Official Starter-Kit Files:**
> At delivery time, the official **Candidate Brief PDF** and starter-kit files (`world.yaml`, `RULES.md`, `eval/sample_sessions.jsonl`, `eval/walkthrough.txt`, starter `README`) have not yet been supplied.
> - No third-party or invented world has been placed at `world.yaml`.
> - An isolated, non-authoritative development fixture exists solely at [dev_non_authoritative_world.yaml](tests/fixtures/dev_non_authoritative_world.yaml) and requires explicit opt-in via `ALLOW_DEV_FIXTURE=1` so it can never silently act as the submission world.
> - Once the official starter kit arrives, place `world.yaml`, `RULES.md`, `eval/sample_sessions.jsonl`, and `eval/walkthrough.txt` at their root/eval paths and run `make test` and `make eval`.

---

## Quick Setup (5 Commands or Fewer)

### POSIX / Git Bash / WSL (with `make`)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
make test
ALLOW_DEV_FIXTURE=1 make run
```

### Windows PowerShell

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python -m pytest
$env:ALLOW_DEV_FIXTURE="1"; python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open **http://localhost:8000** in your browser.

---

## Running with Live Ollama (`qwen3:4b`) vs Mock Mode

1. **Mock Mode (`MOCK_LLM=1`, default):** End-to-end playable application exercising the exact same deterministic rule engine, SQLite persistence, and structured telemetry without requiring Ollama.
2. **Local Model Mode (`MOCK_LLM=0`):**
   - Start Ollama locally and pull `qwen3:4b`: `ollama pull qwen3:4b`
   - Set `MOCK_LLM=0`, `LLM_BASE_URL=http://localhost:11434/v1`, `LLM_MODEL=qwen3:4b` in `.env`
   - Run the application normally on port `8000`.

---

## System Architecture

```
Player Input (untrusted)
   │
   ▼
[Stage 1: Intent Parser (Mock or Qwen3:4b)] ──(timeout/invalid JSON)──► HTTP 503 (DB untouched)
   │  Strict Pydantic validation (extra="forbid", <= 5 actions, exact 8 action types)
   ▼
Clarification? ──(yes)──► HTTP 200 (needs_clarification=true, state untouched)
   │ (no)
   ▼
[Deterministic Rule Engine] (runs on isolated GameState copy)
   │  Sequential execution; halts immediately at first invalid action or terminal state
   │  Validates movement, locks, keys, inventory (cap 5), conservation, health (0..10), coins, trade, use
   ▼
[InvariantChecker.verify] (single-location item conservation, bounds, valid references)
   │
   ▼
[SQLite ACID Commit] + [JSONL TurnTrace]
   │
   ▼
[Stage 2: Grounded Narrator] (receives ONLY confirmed outcomes; deterministic fallback if LLM fails)
```

### Key Subsystems

- **World Loader (`app/world/`):** Reads YAML at startup, validates schema and every room/exit/key/item/NPC/stock/win-condition reference, and checks initial item conservation before serving requests.
- **Deterministic Engine (`app/engine/`):** Enforces all rules across the exact eight action types: `move`, `take`, `drop`, `use`, `talk`, `trade`, `look`, `inventory`.
- **Two-Stage AI Pipeline (`app/ai/`):**
  - *Stage 1 Parser:* Wraps untrusted input inside `<player_input>` delimiters, includes a compact sliding window of recent turns (`HISTORY_WINDOW_TURNS=4`) for stable long-session latency, strips Qwen3 `<think>...</think>` blocks safely, and validates strict JSON (`extra="forbid"`).
  - *Stage 2 Narrator:* Generates literary prose grounded strictly in confirmed execution outcomes, falling back deterministically if the model fails or times out.
- **Persistence (`app/persistence/`):** SQLite via SQLAlchemy storing session state, unlocked doors, inventory, flags, named save slots, and per-turn traces with per-session reentrant locks.
- **Frontend (`frontend/`):** Vanilla HTML5, CSS design tokens, and XSS-safe DOM rendering featuring the parchment story chronicle, live backend state sidebar, Save/Load modals, Help modal, and a toggleable Developer Trace Console (`Alt+D`).

---

## Exact API Reference

| Endpoint | Method | Purpose | Status Codes |
| --- | --- | --- | --- |
| `/api/health` | `GET` | Health check returning `{"ok": true}` | `200` |
| `/api/new` | `POST` | Create/reset session `{"session_id": "g1"}` -> `{"state": {...}}` | `200`, `400` |
| `/api/turn` | `POST` | Process command `{"session_id": "g1", "input": "..."}` -> `{"narration", "actions", "needs_clarification", "state"}` | `200`, `400`, `404`, `503` |
| `/api/status` | `GET` | Non-contract UI metadata (model mode, world title, fixture indicator) | `200` |
| `/api/sessions/{session_id}` | `GET` | Enriched UI session state, room context, and recent traces | `200`, `404` |
| `/api/sessions/{session_id}/traces` | `GET` | Developer Console turn telemetry records | `200`, `404` |
| `/api/saves` | `GET` / `POST` | List or create named save slots | `200`, `400`, `404` |
| `/api/loads` | `POST` | Load a saved slot into a target session | `200`, `400`, `404` |
| `/api/saves/{slot_name}` | `DELETE` | Delete a saved slot | `200`, `404` |

---

## Configuration (`.env.example`)

| Variable | Default | Description |
| --- | --- | --- |
| `WORLD_PATH` | `world.yaml` | Path to official starter-kit world YAML |
| `ALLOW_DEV_FIXTURE` | `0` | Must be `1` to opt into the non-authoritative dev fixture when `world.yaml` is absent |
| `MOCK_LLM` | `1` | `1` for deterministic mock parser/narrator, `0` for live OpenAI-compatible local model |
| `LLM_BASE_URL` | `http://localhost:11434/v1` | OpenAI-compatible endpoint (Ollama) |
| `LLM_MODEL` | `qwen3:4b` | Model identifier |
| `LLM_TIMEOUT_SECONDS` | `25` | Bounded per-call timeout (fits < 30s grading limit) |
| `LLM_DISABLE_THINKING` | `1` | Prepends `/no_think` and strips `<think>` blocks safely |
| `DATABASE_URL` | `sqlite:///./data/game.db` | SQLite database path |
| `TRACE_LOG_PATH` | `data/logs/turns.jsonl` | Structured JSONL trace log path |

---

## Testing & Evaluation

### Automated Tests (`make test` / `python -m pytest`)

Covers unit tests (world loader, invariants, every rule-engine edge case, AI output validation, Qwen3 extraction, mock mode, evaluation runner), persistence/HTTP integration tests, and security tests (prompt injection, extra JSON fields, XSS safety, length limits, session isolation).

### Evaluation (`make eval` / `python -m eval.run_eval`)

Outputs truthful JSON metrics to [eval_results.json](eval/results/eval_results.json):
- **`official_evaluation`:** Replays `eval/sample_sessions.jsonl` and `eval/walkthrough.txt` against `world.yaml`. Currently reports `"status": "missing_official_starter_kit"` with `null` metrics until official files are supplied.
- **`adversarial_dev_fixture_suite`:** Replays 31 cases from [edge_cases.jsonl](eval/edge_cases.jsonl) (prompt injections, rule rejections, clarification, multi-action halt, 24-turn long-session stability, and post-terminal freeze) against the non-authoritative development fixture in `MOCK_LLM=1` mode: **31/31 passed**, **0 rule violations**, **P50 = 1.55 ms**, **P90 = 2.29 ms**, **first-10 avg = 1.716 ms**, **last-10 avg = 1.693 ms**.

---

## Screenshots & Demo Video

- **Screenshots:** `[CANDIDATE TO CAPTURE AFTER OFFICIAL WORLD INTEGRATION — e.g. docs/screenshots/]`
- **Demo Video Link (max 3 min):** `[CANDIDATE TO ADD LINK AFTER RECORDING]`

---

## Known Limitations

- **Official Starter Kit Pending:** Authoritative `world.yaml`, `RULES.md`, `eval/sample_sessions.jsonl`, and `eval/walkthrough.txt` have not yet been integrated; live Qwen3:4b evaluation accuracy against the official world remains unmeasured until those files arrive.
- **Single-Player Local SQLite Scope:** Intentionally omits user authentication, multiplayer concurrency across distributed hosts, and cloud LLM APIs per assessment non-goals.
- **Windows Tooling:** Native GNU `make` is not installed by default on Windows; equivalent PowerShell commands are documented alongside the `Makefile`.
