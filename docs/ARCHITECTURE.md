# LANTERN — System Architecture

## 1. Architectural Thesis

**LANTERN** separates **natural-language understanding & prose narration** (probabilistic LLM boundary) from **state transitions & invariant enforcement** (deterministic Python rule engine).

The LLM **never** mutates state and **never** decides whether an action is legal. Every player input follows a strict unidirectional validation pipeline:

```
Player Input (untrusted)
   │
   ▼
[Stage 1: AI Parser / Mock Parser]  ──(timeout / unavailable)──► HTTP 503 (state unchanged)
   │  (strict JSON schema validation; extra="forbid")
   ▼
Parsed Intent (clarification OR 0..N candidate actions)
   │
   ├─► needs_clarification=True ──► Return question, state untouched
   │
   ▼
[Deterministic Rule Engine] (runs on deep-copied isolated GameState)
   │  Sequential execution: stop at first invalid action
   │  Checks: movement, locks, inventory, conservation, health, coins, trade, use, win/loss
   ▼
[Central Invariant Checker]
   │  Verifies single-location item conservation, capacity, bounds, valid references
   ▼
[SQLite Transactional Commit] (only if invariants hold)
   │
   ▼
[Stage 2: AI Narrator / Mock Narrator] (receives ONLY validated facts; deterministic fallback on failure)
   │
   ▼
API Response + Structured JSONL Trace
```

## 2. Subsystem Responsibilities

| Package | Responsibility | Key Guarantees |
| --- | --- | --- |
| `app/world/` | Load `world.yaml`, validate all schema fields & referential integrity | Fail-fast startup; zero hardcoded world entities; explicit isolation of dev fixtures |
| `app/domain/` | Immutable/validated domain models, the 8 exact actions, `GameState`, `InvariantChecker` | `extra="forbid"` on AI-parsed structures; centralized invariant assertions |
| `app/engine/` | Deterministic rule evaluators & action executors | Sequential multi-action halt-on-first-failure; terminal state freeze |
| `app/ai/` | OpenAI-compatible client (Ollama / Qwen3:4b), Parser, Output Validator, Narrator, Mock engine | Qwen3 thinking isolation; bounded retries & timeouts; untrusted input framing |
| `app/persistence/` | SQLite repository, session service, named save slots, per-session locks | Atomic turn commits; crash/timeout rollback; restart recovery |
| `app/api/` | FastAPI routes matching exact assessment contract (`/api/health`, `/api/new`, `/api/turn`) + save/load/debug endpoints | Exact 200/400/404/503 semantics; safe error reporting |
| `app/observability/` | Structured JSONL turn trace emission and per-phase latency measurement | Real trace records exposed to Developer Console |
| `frontend/` | Literary-adventure Vanilla JS + CSS UI with state sidebar and live Developer Console | XSS-safe rendering, 16 explicit UI states, WCAG contrast & keyboard flow |

## 3. Exact Action Surface

Only the eight specified action types exist:
1. `move` (`direction`)
2. `take` (`item`)
3. `drop` (`item`)
4. `use` (`item`, optional `target`)
5. `talk` (`npc`, optional `topic`)
6. `trade` (`npc`, `operation`: `buy`\|`sell`, `item`, `quantity`)
7. `look` (optional `target`)
8. `inventory`

## 4. Missing Official Starter Kit Status

At project initialization, neither the official **Candidate Brief PDF** nor the **official starter kit** (`world.yaml`, `RULES.md`, `eval/sample_sessions.jsonl`, `eval/walkthrough.txt`, starter `README`) has been supplied in the workspace.

Accordingly:
- The engine is built 100% data-driven against a declarative schema in `app/world/`.
- A clearly marked **non-authoritative development fixture** lives solely under `tests/fixtures/dev_non_authoritative_world.yaml` and requires explicit opt-in (`ALLOW_DEV_FIXTURE=1` or explicit fixture path). It cannot silently masquerade as the authoritative `world.yaml`.
- Evaluation (`eval/run_eval.py`) cleanly distinguishes missing official evaluation inputs from internal edge-case suites and never fabricates official metrics.
