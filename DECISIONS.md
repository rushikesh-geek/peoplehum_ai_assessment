# Engineering Decisions Log (`DECISIONS.md`)

## 1. Two-Stage AI Pipeline Separated by a Deterministic Engine
- **Decision:** Split AI responsibilities into Stage 1 (`IntentParser` proposing strict JSON actions) and Stage 2 (`StoryNarrator` describing confirmed execution outcomes), with the deterministic Python `GameEngine` owning all state transitions in between.
- **Alternatives:** Single-pass LLM generating both narration and state diffs; tool-calling loop where LLM directly executes DB updates.
- **Trade-off & Rationale:** Two stages add one extra model call on ordinary turns (capped at 2 calls/turn), but guarantee that the LLM can never hallucinate item pickups, negative coins, or unreached victories, and allow deterministic fallback narration if Stage 2 fails.

## 2. Qwen3 Thinking Output Strategy (`"think": false`, `/no_think`, & `<think>` Stripping)
- **Decision:** Send `"think": False` (retrying cleanly on HTTP 400 if an OpenAI-compatible server rejects `"think"`) alongside prepending `/no_think` in system prompts when `LLM_DISABLE_THINKING=1`, AND deterministically strip both closed `<think>...</think>` and implicit-open `...</think>` prefixes while preserving extracted reasoning in the Developer Console trace. Validate strictly against `unsupported_intent=true` + non-empty `actions` and unresolved placeholders (`"it"`, `"something"`).
- **Alternatives:** Allowing full chain-of-thought on every turn; relying solely on model-specific non-standard API flags.
- **Trade-off & Rationale:** Eliminates `<think>` token leakage cleanly across Ollama `0.12.3` (`Qwen3 4B Thinking 2507`) and standard OpenAI endpoints, while compact static system prompts optimize Ollama KV prefix reuse (`p_dt=0.18s` cached). On CPU-only `7.43 GiB` RAM hardware, Stage 2 narration with this checkpoint still exceeded `30s`, validating our decision to keep a deterministic fallback in `StoryNarrator`.

## 3. Isolated State Copies & Atomic SQLite Commits
- **Decision:** Execute candidate actions against `state.isolated_copy()`, verify `InvariantChecker.verify()`, and commit `GameSessionRow` + `TurnTraceRow` inside a single SQLAlchemy transaction (`db.begin()`) protected by per-session `RLock`s.
- **Alternatives:** In-place mutation with manual rollback; optimistic concurrency without per-session locks.
- **Trade-off & Rationale:** Slightly higher memory copy overhead per turn (~KB-scale state), in exchange for absolute immunity to partial multi-action corruption, concurrent race conditions, or half-applied mutations on 503 timeouts.

## 4. Centralized Single-Location Item Conservation (`InvariantChecker`)
- **Decision:** Enforce mathematically that every item ID defined in `world.items` exists in **exactly one** location (`inventory`, `room_items`, `npc_stock`, or `consumed_items` only if `consumable=true`), verified at world startup and after every valid action.
- **Alternatives:** Per-handler ad-hoc checks without a centralized verifier.
- **Trade-off & Rationale:** Turns subtle bugs in take/drop/buy/sell/consume logic into immediate `InvariantViolationError` failures rather than silent state corruption.

## 5. Candidate-Authored Fallback World Under Missing Starter-Kit Policy
- **Decision:** Because the official PeopleHum candidate-specific starter kit was not supplied, author a complete original fallback world (`world.yaml` — *LANTERN: The Silent Beacon*, 8 rooms, 12 items, 2 locked doors, 2 keys, 1 shopkeeper) plus matching `RULES.md`, 5 scripted sessions (`eval/sample_sessions.jsonl`, 61 turns), and `eval/walkthrough.txt`, while transparently labeling them as candidate-authored fallback artifacts and reporting `official_starter_kit_evaluation` as `unavailable_not_supplied`.
- **Alternatives:** Leaving `world.yaml` absent and relying solely on a dev fixture; fabricating official starter-kit metrics.
- **Trade-off & Rationale:** Follows the official brief's documented-assumption rule so the product is 100% playable, testable, and verifiable end-to-end without misrepresenting provenance.

## 9. HTTP-Replayed 3-Section Evaluation With Exit Gating
- **Decision:** Make `eval/run_eval.py` execute every candidate-authored and adversarial turn over the real HTTP routes (`/api/new`, `/api/turn`), enforce `InvariantChecker` on persisted SQLite state, and exit nonzero if critical thresholds (`rule_violations == 0`, `walkthrough_success == true`, `action_accuracy >= 0.90`, `100%` adversarial pass) fail.
- **Alternatives:** Calling rule-engine methods directly in Python.
- **Trade-off & Rationale:** Exercises full HTTP serialization, validation, persistence, and parser/narrator wiring on every eval run.

## 6. Compact Bounded Context Window & `127.0.0.1` Default Endpoint
- **Decision:** Place the compact world entity catalog once in the static system prompt (maximizing Ollama KV prefix cache reuse across turns), keep dynamic state plus `HISTORY_WINDOW_TURNS` (4) truncated turn summaries terse in the user prompt, cap outputs at `220`/`160` tokens, and default `LLM_BASE_URL` to `http://127.0.0.1:11434/v1` (fixing an observed ~`2.0s` Windows `localhost` IPv6 fallback stall: `2.3517s` vs `0.3134s`).
- **Alternatives:** Passing the full chat transcript or verbose repeated JSON entity schemas on every turn; defaulting to `localhost`.
- **Trade-off & Rationale:** Prevents quadratic prompt growth in long sessions and avoids Windows dual-stack connection stalls without losing OpenAI compatibility.

## 7. Synchronous `httpx.Client` & FastAPI Sync Route Handlers
- **Decision:** Implement `LocalLLMClient` with synchronous `httpx.Client` and FastAPI synchronous `def` routes (dispatched by FastAPI's AnyIO worker pool).
- **Alternatives:** `httpx.AsyncClient` everywhere.
- **Trade-off & Rationale:** Each turn executes at most two sequential model calls, so sync I/O inside FastAPI's threadpool provides full server concurrency while keeping unit/AI tests fast and avoiding Windows `ProactorEventLoop` `socketpair()` constraints inside restricted environments.

## 8. Vanilla HTML5 / CSS Tokens / ES Modules Frontend
- **Decision:** Build the frontend using modular CSS (`tokens.css`..`responsive.css`) and Vanilla ES modules (`api.js`, `state.js`, `ui.js`, `debug.js`, `game.js`) with explicit `textContent` DOM construction.
- **Alternatives:** React/Vite SPA or Tailwind build chain.
- **Trade-off & Rationale:** Zero Node build tooling, instant startup via FastAPI static mounts, trivial auditability in technical interviews, and strict structural protection against XSS payloads.
