# Engineering Decisions Log (`DECISIONS.md`)

## 1. Two-Stage AI Pipeline Separated by a Deterministic Engine
- **Decision:** Split AI responsibilities into Stage 1 (`IntentParser` proposing strict JSON actions) and Stage 2 (`StoryNarrator` describing confirmed execution outcomes), with the deterministic Python `GameEngine` owning all state transitions in between.
- **Alternatives:** Single-pass LLM generating both narration and state diffs; tool-calling loop where LLM directly executes DB updates.
- **Trade-off & Rationale:** Two stages add one extra model call on ordinary turns (capped at 2 calls/turn), but guarantee that the LLM can never hallucinate item pickups, negative coins, or unreached victories, and allow deterministic fallback narration if Stage 2 fails.

## 2. Qwen3 Thinking Output Strategy (`/no_think` + `<think>` Stripping)
- **Decision:** Suppress reasoning by prepending `/no_think` in system prompts when `LLM_DISABLE_THINKING=1`, AND deterministically strip `<think>...</think>` blocks (including unclosed `<think>` on truncation) while preserving extracted reasoning in the Developer Console trace.
- **Alternatives:** Allowing full chain-of-thought on every turn; relying solely on model-specific non-standard API flags.
- **Trade-off & Rationale:** Cuts parser/narrator latency well inside the 30s grading budget across OpenAI-compatible servers while remaining resilient if a Qwen3 checkpoint still emits `<think>` tokens.

## 3. Isolated State Copies & Atomic SQLite Commits
- **Decision:** Execute candidate actions against `state.isolated_copy()`, verify `InvariantChecker.verify()`, and commit `GameSessionRow` + `TurnTraceRow` inside a single SQLAlchemy transaction (`db.begin()`) protected by per-session `RLock`s.
- **Alternatives:** In-place mutation with manual rollback; optimistic concurrency without per-session locks.
- **Trade-off & Rationale:** Slightly higher memory copy overhead per turn (~KB-scale state), in exchange for absolute immunity to partial multi-action corruption, concurrent race conditions, or half-applied mutations on 503 timeouts.

## 4. Centralized Single-Location Item Conservation (`InvariantChecker`)
- **Decision:** Enforce mathematically that every item ID defined in `world.items` exists in **exactly one** location (`inventory`, `room_items`, `npc_stock`, or `consumed_items` only if `consumable=true`), verified at world startup and after every valid action.
- **Alternatives:** Per-handler ad-hoc checks without a centralized verifier.
- **Trade-off & Rationale:** Turns subtle bugs in take/drop/buy/sell/consume logic into immediate `InvariantViolationError` failures rather than silent state corruption.

## 5. Strict Opt-In Isolation for Non-Authoritative Development Fixture
- **Decision:** Keep `./world.yaml` absent until the official starter kit arrives, store the development fixture under `tests/fixtures/dev_non_authoritative_world.yaml` with `authoritative: false`, and refuse to load it unless `ALLOW_DEV_FIXTURE=1` is explicitly configured.
- **Alternatives:** Shipping a placeholder `world.yaml` at project root.
- **Trade-off & Rationale:** Prevents an invented fixture from ever silently masquerading as the official assessment world during evaluation or submission.

## 6. Compact Bounded Context Window for Long-Session Performance
- **Decision:** Send only current room context, player status, entity ID/alias directory, and the last `HISTORY_WINDOW_TURNS` (4) truncated turn summaries to Stage 1 instead of full chat history.
- **Alternatives:** Passing the entire turn transcript on every request.
- **Trade-off & Rationale:** Keeps prompt token counts nearly constant between turn 1 and turn 100, preventing quadratic latency growth on long sessions.

## 7. Synchronous `httpx.Client` & FastAPI Sync Route Handlers
- **Decision:** Implement `LocalLLMClient` with synchronous `httpx.Client` and FastAPI synchronous `def` routes (dispatched by FastAPI's AnyIO worker pool).
- **Alternatives:** `httpx.AsyncClient` everywhere.
- **Trade-off & Rationale:** Each turn executes at most two sequential model calls, so sync I/O inside FastAPI's threadpool provides full server concurrency while keeping unit/AI tests fast and avoiding Windows `ProactorEventLoop` `socketpair()` constraints inside restricted environments.

## 8. Vanilla HTML5 / CSS Tokens / ES Modules Frontend
- **Decision:** Build the frontend using modular CSS (`tokens.css`..`responsive.css`) and Vanilla ES modules (`api.js`, `state.js`, `ui.js`, `debug.js`, `game.js`) with explicit `textContent` DOM construction.
- **Alternatives:** React/Vite SPA or Tailwind build chain.
- **Trade-off & Rationale:** Zero Node build tooling, instant startup via FastAPI static mounts, trivial auditability in technical interviews, and strict structural protection against XSS payloads.
