# LANTERN — Product & Game Design Brief

## Intended Player

Players who enjoy atmospheric, puzzle-driven text adventures and want natural language freedom without losing the clarity, fairness, and predictability of classic interactive fiction. Also built for technical reviewers who want full visibility into how an AI interpreter interacts with a deterministic game engine.

## Game Experience

LANTERN frames interactive fiction as an illuminated manuscript set inside a midnight-navy and brass frame:
- **Immersion without confusion:** Narrative prose sits front and center on warm parchment, accompanied by an authoritative live sidebar showing location, exits, health, coins, satchel capacity (`x/5`), visible items, and nearby NPCs/merchant stock.
- **Conversational flexibility:** Players write natural phrasing (`"take the tarnished compass and go east"`, `"ask maren about the tide"`, `"buy an oilskin coat"`) rather than rigid two-word parser syntax.
- **In-world accountability:** Illegal or impossible actions (locked gates, fixed scenery, empty pockets, full packs) are blocked cleanly by the deterministic rule engine and narrated naturally in-world rather than crashing or hallucinating success.

## Definition of Fun & Fairness

- **Fairness:** Every resource (health, coins, item ownership, locked doors, win/loss flags) follows verifiable, consistent rules. Items are strictly conserved across rooms, inventory, and merchants so nothing duplicates or vanishes silently.
- **Fun:** Players solve spatial, resource, and dialogue puzzles through exploration and experimentation, receiving clear feedback on partial progress (multi-action commands stop cleanly at the first invalid step while preserving earlier successes) and unambiguous clarification questions when commands lack context.

## Features Implemented

- Complete data-driven YAML world loader & referential integrity validator.
- Deterministic Python rule engine covering all 8 action types (`move`, `take`, `drop`, `use`, `talk`, `trade`, `look`, `inventory`).
- Centralized post-mutation `InvariantChecker` guaranteeing bounds and single-location item conservation.
- Two-stage AI pipeline (`IntentParser` + `StoryNarrator`) compatible with Ollama + `qwen3:4b` and `MOCK_LLM=1`.
- SQLite transactional persistence across server restarts + named Save/Load slots.
- Atmospheric Vanilla JS/CSS UI + toggleable Developer Trace Console (`Alt+D`) exposing genuine parser, engine, and narrator telemetry.
- Comprehensive unit, HTTP integration, security, and evaluation harness (`eval/run_eval.py`).

## Deliberate Scope Cuts

- **No combat stat-trees, crafting trees, or procedural world generation:** Strictly adheres to the eight specified action types and declarative world rules.
- **No user accounts, multiplayer, or cloud APIs:** Local single-user SQLite + local OpenAI-compatible inference keeps latency low and avoids external dependencies.
- **No heavy frontend frameworks:** Semantic HTML5, CSS design tokens, and modular ES modules load instantly with zero build step.

## Future Improvements

1. Complete the full `MOCK_LLM=0` live `qwen3:4b` evaluation sweep ([`eval/run_qwen_eval.py`](eval/run_qwen_eval.py)) on a GPU or higher-RAM host (on the current `7.43 GiB` RAM CPU-only laptop, warm Stage 1 parser probes passed in `10.25s–21.07s` across `10/12` edge cases, while cold page-in calls and Stage 2 `Qwen3-4B-Thinking-2507` narration timed out at `30s` and fell back deterministically), and integrate official PeopleHum starter-kit files if supplied.
2. Optional collapsible room-graph minimap rendered strictly from discovered rooms in SQLite state.
