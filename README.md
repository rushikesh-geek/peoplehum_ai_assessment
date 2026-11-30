# LANTERN — AI-Powered Interactive Adventure

**LANTERN** (*The Silent Beacon*) is a complete, locally runnable implementation of the PeopleHum Technologies AI Game Master assessment. It separates natural-language intent parsing and prose narration (Stage 1 & Stage 2 AI, or deterministic `MOCK_LLM=1`) from a strictly deterministic Python rule engine, centralized state-invariant checker, transactional SQLite persistence, and a literary interactive UI with a live Developer Trace Console.

> [!IMPORTANT]
> **Candidate-Authored Fallback Materials Disclosure:**
> The official PeopleHum candidate-specific starter kit (`world.yaml`, `RULES.md`, `eval/sample_sessions.jsonl`, `eval/walkthrough.txt`, starter `README`) was not supplied. Per the assessment brief's documented-assumption rule, [`world.yaml`](world.yaml), [`RULES.md`](RULES.md), [`eval/sample_sessions.jsonl`](eval/sample_sessions.jsonl), and [`eval/walkthrough.txt`](eval/walkthrough.txt) are **independently authored fallback materials** (8 rooms, 12 unique items, 2 locked doors, 2 keys, 1 shopkeeper) rather than official PeopleHum starter-kit files. Official starter-kit metrics are explicitly reported as unavailable in [`eval/results/eval_results.json`](eval/results/eval_results.json).

---

## Key Features

- **Exact 8 Action Types:** `move`, `take`, `drop`, `use`, `talk`, `trade`, `look`, `inventory`.
- **Deterministic Rule Authority:** Validates exits, locked doors & keys, 5-item inventory capacity, portability, `0..10` health bounds, non-negative coins, fixed-price merchant buy/sell with explicit rounding, sequential multi-action execution halting at the first invalid step, and terminal win/loss freeze.
- **Single-Location Item Conservation:** `InvariantChecker` verifies at world load and after every valid action that all 12 items exist in exactly one place (room, player inventory, shopkeeper stock, or explicitly consumed consumables).
- **Two-Stage AI Pipeline (`qwen3:4b` / `MOCK_LLM=1`):** Strict Pydantic schema validation (`extra="forbid"`), Qwen3 `<think>...</think>` isolation, compact bounded context window (`HISTORY_WINDOW_TURNS=4`), prompt-injection framing, and post-narration grounding guard with deterministic fallback.
- **Transactional SQLite Persistence:** ACID turn commits, per-session concurrency locks, restart recovery, and named Save/Load slots.
- **Atmospheric Frontend + Developer Console:** Midnight-navy & warm-parchment UI optimized for `1280px` desktop, XSS-safe DOM rendering, and a toggleable Developer Console (`Alt+D`) displaying genuine backend turn traces.

---

## Quick Setup (5 Commands or Fewer)

### POSIX / Git Bash / WSL (with `make`)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
make test
make run
```

### Windows PowerShell

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python -m pytest
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open **http://localhost:8000** in your browser.

---

## Running with Live Ollama (`qwen3:4b`) vs Mock Mode

1. **Mock Mode (`MOCK_LLM=1`, default):** End-to-end playable application exercising the real rule engine, SQLite persistence, HTTP APIs, and Developer Console traces without needing a model server.
2. **Local Model Mode (`MOCK_LLM=0`, verified on `D:\Ollama` + `qwen3:4b`):**
   - Ollama `0.12.3` is installed at `D:\Ollama\ollama.exe` with `OLLAMA_MODELS=D:\Ollama\Models` (`qwen3:4b`, `2,497,293,931` bytes, `Q4_K_M`, 6 files in `D:\Ollama\Models`).
   ```powershell
   $env:OLLAMA_MODELS = "D:\Ollama\Models"
   $env:OLLAMA_HOST = "127.0.0.1:11434"
   & "D:\Ollama\ollama.exe" serve
   & "D:\Ollama\ollama.exe" pull qwen3:4b
   ```
   Set `MOCK_LLM=0`, `LLM_BASE_URL=http://127.0.0.1:11434/v1` (avoids ~2.0s Windows `localhost` IPv6 fallback latency), `LLM_MODEL=qwen3:4b`, `LLM_API_KEY=none`, and `LLM_TIMEOUT_SECONDS=30`, then start the server on port `8000`:
   ```powershell
   python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```

---

## Architecture & Request Lifecycle

```
Player Input (untrusted)
   │
   ▼
[Stage 1: Intent Parser (Mock or Qwen3:4b)] ──(timeout / malformed JSON)──► HTTP 503 (DB untouched)
   │  Strict Pydantic validation (extra="forbid", <= 5 actions, exact 8 action types)
   ▼
Needs Clarification? ──(yes)──► HTTP 200 (needs_clarification=true, state untouched)
   │ (no)
   ▼
[Deterministic Rule Engine] (runs under per-session RLock on isolated GameState copy)
   │  Sequential execution; halts at first invalid action or terminal win/loss state
   ▼
[InvariantChecker.verify] (item conservation across all 12 items, capacity, bounds)
   │
   ▼
[SQLite ACID Commit] + [JSONL TurnTrace]
   │
   ▼
[Stage 2: Grounded Narrator] (confirmed facts only; anti-hallucination guard + deterministic fallback)
```

- **World & Rules:** [`world.yaml`](world.yaml), [`RULES.md`](RULES.md), [`app/world/`](app/world/loader.py).
- **Rule Engine & Invariants:** [`app/engine/`](app/engine/executor.py), [`app/domain/`](app/domain/invariants.py).
- **AI Pipeline:** [`app/ai/`](app/ai/parser.py).
- **Persistence & API:** [`app/persistence/`](app/persistence/session_service.py), [`app/api/`](app/api/routes.py), [`app/main.py`](app/main.py).
- **Frontend:** [`frontend/`](frontend/index.html).

---

## Exact API Contract

| Endpoint | Method | Contract | Status Codes |
| --- | --- | --- | --- |
| `/api/health` | `GET` | `{"ok": true}` | `200` |
| `/api/new` | `POST` | Request `{"session_id": "g1"}` -> `{"state": {"room", "inventory", "health", "coins", "flags", "status"}}` | `200`, `400` |
| `/api/turn` | `POST` | Request `{"session_id": "g1", "input": "..."}` -> `{"narration", "actions", "needs_clarification", "state"}` | `200`, `400`, `404`, `503` |
| `/api/status` | `GET` | UI metadata (active mode, model identifier, world title) | `200` |
| `/api/sessions/{session_id}` | `GET` | Enriched UI room/inventory/NPC view + recent turn traces | `200`, `404` |
| `/api/sessions/{session_id}/traces` | `GET` | Developer Console turn telemetry records | `200`, `404` |
| `/api/saves` | `GET` / `POST` | List or save named chapter snapshots | `200`, `400`, `404` |
| `/api/loads` | `POST` | Load a saved chapter into a session | `200`, `400`, `404` |
| `/api/saves/{slot_name}` | `DELETE` | Delete a named save slot | `200`, `404` |

---

## Configuration (`.env.example`)

| Variable | Default | Purpose |
| --- | --- | --- |
| `WORLD_PATH` | `world.yaml` | Path to authoritative world YAML |
| `ALLOW_DEV_FIXTURE` | `0` | Explicit opt-in only if pointing at a `authoritative: false` dev fixture |
| `MOCK_LLM` | `1` | `1` for deterministic mock parser/narrator; `0` for Ollama/OpenAI-compatible LLM |
| `LLM_BASE_URL` | `http://127.0.0.1:11434/v1` | Local OpenAI-compatible inference base URL |
| `LLM_MODEL` | `qwen3:4b` | Model name |
| `LLM_TIMEOUT_SECONDS` | `25` | Bounded request timeout (`30` recommended on CPU-only Ollama) |
| `LLM_DISABLE_THINKING` | `1` | Prepends `/no_think` and strips `<think>` blocks safely |
| `DATABASE_URL` | `sqlite:///./data/game.db` | SQLite database URI |
| `TRACE_LOG_PATH` | `data/logs/turns.jsonl` | Structured JSONL turn trace log |

---

## Evaluation Methodology & Measured Results

Run `make eval` (or `python -m eval.run_eval`). The runner executes turns over the **actual HTTP API** (`/api/new`, `/api/turn`), checks `InvariantChecker` after every turn, verifies HTTP `400`/`404`/`503` failure modes, writes [`eval/results/eval_results.json`](eval/results/eval_results.json), and exits nonzero if any critical gate fails.

### Verified Metrics (`MOCK_LLM=1`, observed in `eval/results/eval_results.json` & `pytest`)

- **Automated Test Suite (`python -m pytest -v`):** `62 passed in 10.66s` (unit, 20-category parser/narrator pipeline, rule engine & edge cases, invariants, world loader, Silent Beacon world, HTTP API contracts, SQLite persistence/concurrency/restart, and security suites).

| Suite | Mode / Model | Scope | Action Accuracy | State Match | Rule Violations | Walkthrough | P50 / P90 Latency | First-10 vs Last-10 Avg |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **`candidate_authored_evaluation`** | `mock` (`mock-deterministic`) | 5 sessions (61 turns) + 30-turn walkthrough | **1.0000** (`61/61`) | **1.0000** (`61/61`) | **0** | **Won (`true`)** | `7.206 ms` / `10.255 ms` | `6.444 ms` vs `7.665 ms` |
| **`adversarial_evaluation`** | `mock` (`mock-deterministic`) | 53 HTTP cases (invalid moves, capacity, wrong key, coin/conservation attacks, multi-action halt, prompt injection, 400/404/503) | **1.0000** (`53/53`) | — | **0** | — | `8.018 ms` / `10.428 ms` | `6.563 ms` vs `8.783 ms` |
| **`official_starter_kit_evaluation`** | — | Official PeopleHum starter kit | `null` (`unavailable_not_supplied`) | `null` | `null` | `null` | `null` | `null` |

### Partial Live Inference Probes (`MOCK_LLM=0`, Ollama `0.12.3` + `qwen3:4b` on CPU)

- **Targeted Stage 1 Parser Probes (partial — NOT a complete live assessment):**
  - `10/12` edge-case probes completed under `LLM_TIMEOUT_SECONDS=30` (`01_go_east` and `08_ctx_ref` timed out cold before KV cache warm-up; warm calls completed in `10.25s–21.07s`). Pronoun resolution, ambiguous object, prompt injection, rule override, shop buy/sell, and mixed valid+locked parsed accurately; after validator/prompt hardening, ambiguous target (`18.37s`), bare `"go"` (`50.75s` across 2 attempts), and contradiction (`15.10s`) returned `needs_clarification=true` with `actions=[]`.
- **Stage 2 Narrator & Full Live Walkthrough (incomplete):**
  - On the `7.43 GiB` RAM CPU-only test host (`Intel Core Ultra 5 125H`, no discrete GPU), `Qwen3-4B-Thinking-2507` Stage 2 narration exceeded the `30s` call timeout (`30.71s–31.49s`; streaming check `53.67s`), cleanly triggering `StoryNarrator`'s `deterministic-fallback` prose without crashing or leaking errors. A full live `MOCK_LLM=0` walkthrough was therefore not completed via [`eval/run_qwen_eval.py`](eval/run_qwen_eval.py).

---

## Failure Analysis (Defects Caught & Fixed)

1. **Key Target Bypass (`app/engine/items.py`):** Early audit found `execute_use` ignored non-exit targets on key rules with `unlocks_matching_locked_exit: true`. Fixed to strictly reject unrelated targets with `invalid_target`.
2. **Intra-Turn Pronoun Context (`app/ai/mock.py`):** Multi-action commands like `"take driftwood ledger and read it"` failed to resolve `"it"` within the same turn until prior parsed actions were propagated into `_last_referenced_entity()`.
3. **Pre-Turn Console Session Display (`frontend/js/debug.js`):** Real Chrome testing caught the Developer Console showing `Session: —` right after loading a save with zero new turns; updated `clearConsoleFields()` to display the active `sessionId`.
4. **Windows SQLite File Handle Cleanup (`eval/run_eval.py`):** Un-disposed SQLAlchemy connection pools blocked `TemporaryDirectory` cleanup on Windows (`WinError 32`); fixed via `RuntimeContainer.close()` calling `db_engine.dispose()`.
5. **Live `qwen3:4b` & Windows Loopback Hardening (`app/ai/`, `app/config.py`):** Real Ollama `0.12.3` probes revealed implicit-open `</think>` prefixes, HTTP 400 rejection of `"think"` on non-Ollama OpenAI servers, a ~`2.0s` Windows IPv6 fallback delay on `localhost`, and `unsupported_intent=true` responses carrying stray actions or literal `"it"`/`"something"` strings. Fixed across `client.py`, `prompts.py`, `output_validator.py`, and `.env.example`/`config.py`.

---

## Screenshots & Demo Materials

Captured from live headless Chrome at `1280×860` against `http://127.0.0.1:8000` (`0` browser console errors, `0` horizontal overflow):

- Initial Load: [`docs/screenshots/01_initial_load.png`](docs/screenshots/01_initial_load.png)
- Shopkeeper Trade & Satchel Update: [`docs/screenshots/02_market_trade.png`](docs/screenshots/02_market_trade.png)
- Rejection, Clarification & Developer Trace Console: [`docs/screenshots/03_rejected_and_console.png`](docs/screenshots/03_rejected_and_console.png)
- Victory Banner (`The Beacon Crown`): [`docs/screenshots/04_victory_screen.png`](docs/screenshots/04_victory_screen.png)
- 3-Minute Demo Script & Checklist: [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md)
- **Demo Video Link (max 3 min):** `[CANDIDATE TO RECORD AND ADD HOSTED LINK]`

---

## Known Limitations

- **Official Starter Kit Not Supplied:** `world.yaml`, `RULES.md`, `eval/sample_sessions.jsonl`, and `eval/walkthrough.txt` are independently authored fallback files.
- **CPU-Only `qwen3:4b` Latency & Incomplete Live Suite:** Ollama `0.12.3` and `qwen3:4b` are installed and verified (`D:\Ollama`, `D:\Ollama\Models`), and warm Stage 1 parser calls completed in `10.25s–21.07s` on `10/12` targeted edge probes. However, on this `7.43 GiB` RAM CPU-only laptop, cold page-in calls and Stage 2 `Qwen3-4B-Thinking-2507` narration exceeded `30s`, causing Stage 2 to exercise its deterministic fallback and leaving the full [`eval/run_qwen_eval.py`](eval/run_qwen_eval.py) suite incomplete. A GPU or higher-RAM host is recommended for full live `MOCK_LLM=0` throughput within `<=30s`.
- **Windows GNU `make`:** `make` is not preinstalled in standard Windows PowerShell; equivalent PowerShell commands are documented above alongside [`Makefile`](Makefile).
