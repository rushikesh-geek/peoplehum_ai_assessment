# LANTERN — 3-Minute Demo Script & Recording Checklist

## Pre-Recording Verification Checklist

- [ ] Clean start (`python -m uvicorn app.main:app --host 0.0.0.0 --port 8000`)
- [ ] `MOCK_LLM=1` (or live Ollama `qwen3:4b` running with `MOCK_LLM=0`)
- [ ] Browser opened at `http://localhost:8000` at `1280x800` or `1440x900`
- [ ] Developer Console shortcut (`Alt+D`) verified
- [ ] Latest `eval/results/eval_results.json` open or ready to display

---

## Scripted Walkthrough (3:00 Max)

### `0:00 – 0:30` | Introduction & Architecture Thesis
- Open `http://localhost:8000` showing **LANTERN — The Silent Beacon**.
- Introduce the core engineering boundary:
  - *"LANTERN separates probabilistic language understanding from deterministic game rules. Every natural-language command is parsed into one of eight strict JSON actions, validated by a deterministic Python rule engine against `world.yaml`, checked by an invariant verifier, committed atomically to SQLite, and narrated strictly from confirmed facts."*

### `0:30 – 2:00` | Live End-to-End Gameplay & Console Inspection
1. **Initial state & normal action (`0:30–0:45`):**
   - Point out sidebar state (`Harbor Gate`, `Health 10/10`, `Coins 5`, `0/5 items`).
   - Submit: `look around` -> show grounded opening & room items.
2. **Multi-action command (`0:45–1:00`):**
   - Submit: `take tarnished compass and go east` -> show inventory (`1/5`), room transition (`Saltwind Exchange`), and Maren appearing in the sidebar.
3. **Shopkeeper dialogue & fixed-price trade (`1:00–1:20`):**
   - Submit: `ask maren about tide` -> show topic dialogue & flag update.
   - Submit: `sell tarnished compass and buy oilskin coat` -> highlight coin updates (`5 -> 7 -> 4`) and inventory (`oilskin_coat`).
4. **In-world rejected action (`1:20–1:35`):**
   - Submit: `go west, go north` -> `Iron Grate` is locked! Show in-world rejection presentation AND multi-action halt (`go west` succeeded to `Harbor Gate`, `go north` blocked with `exit_locked`).
5. **Save & Load (`1:35–1:48`):**
   - Click **Save**, name slot `harbor_checkpoint`, click **New Game** (`Coins 5`, empty satchel), then click **Load** and restore `harbor_checkpoint` (`Coins 4`, `oilskin_coat` restored!).
6. **Developer Trace Console (`1:48–2:00`):**
   - Press `Alt+D` (or click **Console**) -> inspect actual `Session ID`, `Turn ID`, `Parsed Actions`, `Rule-Engine Decisions`, `Rejection Reasons`, `State Before/After`, and `Parser / Engine / Narrator` latencies.

### `2:00 – 3:00` | Architecture, Evaluation Results & Limitations
- Switch briefly to the architecture diagram in `README.md` and `eval/results/eval_results.json`.
- Highlight real measured metrics:
  - **5 candidate-authored sessions (61 turns) + 30-turn walkthrough:** `100%` action accuracy (`MOCK_LLM=1`), `100%` state match, `0` rule violations, walkthrough won (`beacon_lit=true`).
  - **53 adversarial HTTP cases:** `53/53` passed, `0` rule violations (including prompt injection, wrong key, capacity overflow, multi-action halt, HTTP 503 timeout/malformed rollback).
- State limitation & next improvement honestly:
  - *"Because the candidate-specific starter kit was not supplied, `world.yaml` and `sample_sessions.jsonl` are candidate-authored fallback artifacts. Ollama `0.12.3` and `qwen3:4b` are installed locally (`D:\Ollama`, `D:\Ollama\Models`): warm Stage 1 parser probes succeeded (`10.25s–21.07s`), while cold page-in calls and Stage 2 narration exceeded the `30s` budget on our `7.43 GiB` CPU-only laptop, so Stage 2 exercised its deterministic fallback and a full live `MOCK_LLM=0` suite awaits a GPU or higher-RAM host."*
