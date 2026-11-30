# AI Engineering Log (`AI_LOG.md`)

## Tools Used
- Antigravity coding assistant (autonomous multi-phase engineering inside local repository).
- Local test & verification tools: `pytest` (`62` tests), `httpx.MockTransport`, `uvicorn`, `eval/run_eval.py`, `eval/run_qwen_eval.py`, Ollama `0.12.3` (`D:\Ollama\ollama.exe`) + `qwen3:4b` (`D:\Ollama\Models`).

## Tasks Assisted by AI
1. Greenfield project scaffolding, configuration management, and architectural documentation (`docs/ARCHITECTURE.md`).
2. Data-driven YAML world loader, referential validator, and centralized `InvariantChecker`.
3. Deterministic rule engine for all eight action types (`move`, `take`, `drop`, `use`, `talk`, `trade`, `look`, `inventory`), multi-action halt-on-first-failure, and terminal freeze.
4. Two-stage AI pipeline (`IntentParser`, `StoryNarrator`, `LocalLLMClient` with Qwen3 `<think>` handling, `OutputValidator` with `extra="forbid"`, and data-driven `MockParser` / `MockNarrator`).
5. SQLite persistence (`SQLAlchemy`), FastAPI contract endpoints, security/integration tests, adversarial evaluation harness, and Vanilla JS/CSS UI + Developer Console.

## Representative Prompts Used
1. *"Design an independent, strictly data-driven Python architecture separating LLM intent parsing and grounded narration from a deterministic rule engine with centralized item conservation and atomic SQLite commits."*
2. *"Implement strict Pydantic validation (`extra="forbid"`) for the exact 8 action types and safe `<think>...</think>` extraction for `qwen3:4b` over OpenAI-compatible chat completions."*
3. *"Build an XSS-safe Vanilla JS/CSS literary adventure interface ('LANTERN') with a warm parchment chronicle, live backend sidebar, Save/Load modals, and a toggleable Developer Console displaying real turn traces."*
4. *"Create a truthful evaluation runner (`eval/run_eval.py`) that replays official starter-kit files when supplied without inventing metrics when missing, alongside an isolated adversarial/long-session benchmark."*

## Representative AI-Generated Mistakes Caught & Fixed
1. **Pronoun Context Lookup Missed `LookAction.target`:**
   - *Bug:* `MockParser._last_referenced_entity()` initially checked only `"item"` and `"npc"` keys inside previous action `args`, ignoring `"target"` from `LookAction`. Consequently, `"inspect torn note"` followed by `"take it"` failed pronoun resolution in `test_mock_parser_handles_multi_action_pronouns_clarification_and_injection`.
   - *Catch & Fix:* Caught immediately by `pytest`; updated `_last_referenced_entity()` to inspect `args["target"]` against `world.items` / `world.npcs`.
2. **Windows SQLite File Handle Lock in `TemporaryDirectory` Cleanup:**
   - *Bug:* `eval/run_eval.py` built a `RuntimeContainer` inside `tempfile.TemporaryDirectory()` without disposing the SQLAlchemy `Engine`, causing Windows `PermissionError [WinError 32]` on `eval.db` deletion.
   - *Catch & Fix:* Caught by `python -m eval.run_eval` and `tests/unit/test_eval_runner.py`; added `RuntimeContainer.close()` calling `db_engine.dispose()`, wired into both `try/finally` in `run_eval.py` and FastAPI lifespan shutdown.
3. **Async Event-Loop `socket.socketpair()` Friction in Restricted Windows Sandbox:**
   - *Bug:* Using `asyncio.run(...)` with `httpx.AsyncClient` triggered Windows `ProactorEventLoop` `socket.socketpair()` hangs during sandboxed unit testing.
   - *Catch & Fix:* Caught during Phase 3 test execution; simplified `LocalLLMClient`, `IntentParser`, and `StoryNarrator` to synchronous `httpx.Client` (matching FastAPI's threadpool execution for `def` endpoints) so all unit, AI, persistence, and security tests execute fast and reliably.
4. **Silent Target Bypass on Key `use` Rules & Console Empty Session Display:**
   - *Bug:* `execute_use` ignored invalid targets when `unlocks_matching_locked_exit=True`, and `debug.js` showed `Session: —` before the first turn on a freshly loaded save.
   - *Catch & Fix:* Caught during P0 code audit and live headless Chrome verification; added strict `invalid_target` validation in `app/engine/items.py` and wired `activeSessionId` into `clearConsoleFields()` in `frontend/js/debug.js`.
5. **Live `qwen3:4b` Implicit `</think>`, Stray Actions on Rejection, & Narrator CPU Timeout (`MOCK_LLM=0`):**
   - *Bug:* Real Ollama `0.12.3` (`Qwen3 4B Thinking 2507`, `D:\Ollama\Models`) emitted implicit-open `...</think>` prefixes without opening `<think>`, returned non-empty `actions` alongside `unsupported_intent=true`, copied `"it"`/`"something"` placeholders, and exceeded `30s` on cold page-in and Stage 2 `StoryNarrator` prose on `7.43 GiB` CPU hardware.
   - *Catch & Fix:* Added `...</think>` prefix extraction + `"think": False` (with HTTP 400 fallback) in `app/ai/client.py`, tightened `app/ai/output_validator.py` and `app/ai/prompts.py`, switched default `LLM_BASE_URL` to `127.0.0.1`, and verified `10/12` targeted parser edge probes (`10.25s–21.07s` warm) plus deterministic Stage 2 fallback under `30s` timeouts. Full `eval/run_qwen_eval.py` remains incomplete on this CPU host.

## Development Hours
- `[CANDIDATE TO FILL IN — e.g., Total active engineering, official world integration, and demo recording hours]`
