"""Transactional session orchestration combining AI, Rule Engine, Persistence, and Tracing."""

from __future__ import annotations

from dataclasses import dataclass
import re
from threading import Lock, RLock
import time
from typing import Any

from app.ai.narrator import StoryNarrator
from app.ai.parser import IntentParser
from app.config import Settings
from app.domain.actions import ActionExecutionResult
from app.domain.exceptions import (
    InvalidRequestError,
    ModelOutputError,
    ModelUnavailableError,
    SaveLoadError,
)
from app.domain.invariants import InvariantChecker
from app.domain.models import WorldDefinition
from app.domain.state import GameState, PublicGameState, TurnSummary, initial_state_from_world
from app.engine.executor import GameEngine
from app.observability.logger import JsonlTraceWriter
from app.observability.tracing import TurnTrace
from app.persistence.repository import SessionRepository

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")


def validate_identifier(raw: str, label: str = "session_id") -> str:
    """Validate safe identifier format to prevent path/SQL/cross-session confusion."""
    cleaned = raw.strip()
    if not cleaned or not _SAFE_ID_RE.match(cleaned):
        raise InvalidRequestError(
            f"Invalid {label}: must be 1-64 alphanumeric, '-', '_', or '.' characters."
        )
    return cleaned


@dataclass
class TurnExecutionOutput:
    """Result returned by GameSessionService.process_turn."""

    narration: str
    actions: list[ActionExecutionResult]
    needs_clarification: bool
    state: PublicGameState
    trace: TurnTrace


class GameSessionService:
    """Thread-safe coordinator enforcing transactional turn execution and invariants."""

    def __init__(
        self,
        *,
        settings: Settings,
        world: WorldDefinition,
        repository: SessionRepository,
        parser: IntentParser,
        narrator: StoryNarrator,
        engine: GameEngine,
        trace_writer: JsonlTraceWriter,
    ) -> None:
        self._settings = settings
        self._world = world
        self._repo = repository
        self._parser = parser
        self._narrator = narrator
        self._engine = engine
        self._trace_writer = trace_writer
        self._locks_guard = Lock()
        self._session_locks: dict[str, RLock] = {}

    def _lock_for(self, session_id: str) -> RLock:
        with self._locks_guard:
            if session_id not in self._session_locks:
                self._session_locks[session_id] = RLock()
            return self._session_locks[session_id]

    def new_game(self, session_id: str) -> PublicGameState:
        """Initialize or reset a session cleanly with authoritative starting state."""
        sid = validate_identifier(session_id, "session_id")
        with self._lock_for(sid):
            state = initial_state_from_world(self._world)
            InvariantChecker.verify(state, self._world)
            self._repo.upsert_session(session_id=sid, world=self._world, state=state)
            return state.to_public()

    def get_session_details(self, session_id: str) -> dict[str, Any]:
        """Return enriched read-only view of session state, room context, and traces for UI."""
        sid = validate_identifier(session_id, "session_id")
        with self._lock_for(sid):
            state = self._repo.get_session_state(sid, self._world)
            room = self._world.rooms[state.room]
            visible_items = [
                {
                    "id": i_id,
                    "name": self._world.items[i_id].name,
                    "description": self._world.items[i_id].description.strip(),
                    "portable": self._world.items[i_id].portable,
                }
                for i_id in state.room_items.get(room.id, [])
            ]
            present_npcs = [
                {
                    "id": n_id,
                    "name": self._world.npcs[n_id].name,
                    "description": self._world.npcs[n_id].description.strip(),
                    "is_merchant": self._world.npcs[n_id].is_merchant,
                    "topics": list(self._world.npcs[n_id].topics.keys()),
                    "stock": [
                        {
                            "id": item_id,
                            "name": self._world.items[item_id].name,
                            "price": state.npc_prices[n_id][item_id],
                        }
                        for item_id in state.npc_stock.get(n_id, [])
                    ],
                }
                for n_id in room.npcs
            ]
            exits = {
                d: {
                    "direction": d,
                    "target_room_name": self._world.rooms[ex.target_room].name,
                    "locked": ex.locked,
                    "description": ex.description,
                }
                for d, ex in room.exits.items()
            }
            inventory_details = [
                {
                    "id": i_id,
                    "name": self._world.items[i_id].name,
                    "description": self._world.items[i_id].description.strip(),
                    "consumable": self._world.items[i_id].consumable,
                    "usable": bool(self._world.items[i_id].use_rules),
                }
                for i_id in state.inventory
            ]
            traces = self._repo.get_recent_traces(sid, limit=15)
            return {
                "session_id": sid,
                "state": state.to_public().model_dump(mode="json"),
                "room_info": {
                    "id": room.id,
                    "name": room.name,
                    "chapter": room.chapter,
                    "description": room.description.strip(),
                    "exits": exits,
                    "visible_items": visible_items,
                    "present_npcs": present_npcs,
                },
                "inventory_details": inventory_details,
                "rules_summary": {
                    "inventory_capacity": self._world.rules.inventory_capacity,
                    "min_health": self._world.rules.min_health,
                    "max_health": self._world.rules.max_health,
                },
                "world_meta": {
                    "title": self._world.metadata.title,
                    "subtitle": self._world.metadata.subtitle,
                    "intro_narration": self._world.metadata.intro_narration.strip(),
                    "is_non_authoritative_fixture": self._world.is_non_authoritative_fixture,
                    "fixture_warning": self._world.metadata.fixture_warning,
                },
                "turn_count": state.turn_count,
                "last_narration": state.last_narration,
                "traces": [t.model_dump(mode="json") for t in traces],
            }

    def get_traces(self, session_id: str, limit: int = 20) -> list[dict[str, Any]]:
        """Return recent TurnTrace records for an existing session."""
        sid = validate_identifier(session_id, "session_id")
        with self._lock_for(sid):
            self._repo.get_session_state(sid, self._world)
            return [t.model_dump(mode="json") for t in self._repo.get_recent_traces(sid, limit=limit)]

    def process_turn(self, session_id: str, raw_input: str) -> TurnExecutionOutput:
        """Process one player turn atomically under per-session lock."""
        sid = validate_identifier(session_id, "session_id")
        if not isinstance(raw_input, str) or not raw_input.strip():
            raise InvalidRequestError("Player 'input' must be a non-empty string.")
        if len(raw_input) > self._settings.max_input_chars:
            raise InvalidRequestError(
                f"Player 'input' exceeds maximum allowed length of {self._settings.max_input_chars} characters."
            )

        player_input = raw_input.strip()
        turn_started = time.perf_counter()

        with self._lock_for(sid):
            current_state = self._repo.get_session_state(sid, self._world)
            before_public = current_state.to_public().model_dump(mode="json")
            next_turn_num = current_state.turn_count + 1

            # 1. Terminal state protection: never mutate or parse after win/loss
            if current_state.status != "playing":
                nar_out = self._narrator.narrate(
                    player_input=player_input,
                    before_state=current_state,
                    after_state=current_state,
                    world=self._world,
                    results=[],
                    already_terminal=True,
                )
                total_ms = round((time.perf_counter() - turn_started) * 1000.0, 2)
                trace = TurnTrace(
                    session_id=sid,
                    turn_number=next_turn_num,
                    player_input=player_input,
                    model_id=nar_out.model,
                    pipeline_mode=nar_out.mode,
                    schema_validation={"valid": True, "skipped_terminal": True},
                    state_before=before_public,
                    state_after=before_public,
                    narrator_latency_ms=nar_out.latency_ms,
                    total_latency_ms=total_ms,
                    narrator_meta=nar_out.request_meta,
                )
                self._emit_trace(trace, persist=True)
                return TurnExecutionOutput(
                    narration=nar_out.text,
                    actions=[],
                    needs_clarification=False,
                    state=current_state.to_public(),
                    trace=trace,
                )

            # 2. Stage 1 Parser (isolated from DB mutation on timeout or malformed response)
            try:
                parse_out = self._parser.parse(player_input, current_state, self._world)
            except (ModelUnavailableError, ModelOutputError) as exc:
                total_ms = round((time.perf_counter() - turn_started) * 1000.0, 2)
                err_cat = "model_unavailable" if isinstance(exc, ModelUnavailableError) else "model_output_error"
                trace = TurnTrace(
                    session_id=sid,
                    turn_number=next_turn_num,
                    player_input=player_input,
                    model_id=self._settings.llm_model,
                    pipeline_mode="mock" if self._settings.mock_llm else "llm",
                    schema_validation={"valid": False, "error": str(exc)},
                    state_before=before_public,
                    state_after=before_public,
                    total_latency_ms=total_ms,
                    error_category=err_cat,
                    error_detail=str(exc),
                )
                self._emit_trace(trace, persist=True)
                raise

            parsed = parse_out.response
            parsed_actions_dump = [a.model_dump(mode="json") for a in parsed.actions]

            # 3. Clarification request: do not mutate state
            if parsed.needs_clarification:
                question = parsed.clarification_question or "Could you clarify what you mean?"
                total_ms = round((time.perf_counter() - turn_started) * 1000.0, 2)
                trace = TurnTrace(
                    session_id=sid,
                    turn_number=next_turn_num,
                    player_input=player_input,
                    model_id=parse_out.model,
                    pipeline_mode=parse_out.mode,
                    model_request_meta=parse_out.request_meta,
                    raw_model_response=parse_out.raw_response,
                    thinking_text=parse_out.thinking_text,
                    parsed_actions=[],
                    schema_validation={"valid": parse_out.schema_valid},
                    needs_clarification=True,
                    clarification_question=question,
                    state_before=before_public,
                    state_after=before_public,
                    parser_latency_ms=parse_out.latency_ms,
                    total_latency_ms=total_ms,
                )
                self._emit_trace(trace, persist=True)
                return TurnExecutionOutput(
                    narration=question,
                    actions=[],
                    needs_clarification=True,
                    state=current_state.to_public(),
                    trace=trace,
                )

            # 4. Deterministic Rule Engine
            eng_started = time.perf_counter()
            if parsed.unsupported_intent and not parsed.actions:
                working_state = current_state.isolated_copy()
                results: list[ActionExecutionResult] = []
                terminal_narration = None
                unsupported_reason = parsed.unsupported_reason or "That action is not supported."
            else:
                outcome = self._engine.execute_actions(current_state, self._world, parsed.actions)
                working_state = outcome.new_state
                results = outcome.results
                terminal_narration = outcome.terminal_narration
                unsupported_reason = None
            engine_ms = round((time.perf_counter() - eng_started) * 1000.0, 2)

            # 5. Stage 2 Grounded Narrator (deterministic fallback if LLM fails)
            nar_out = self._narrator.narrate(
                player_input=player_input,
                before_state=current_state,
                after_state=working_state,
                world=self._world,
                results=results,
                terminal_narration=terminal_narration,
                unsupported_reason=unsupported_reason,
            )

            # 6. Update sliding turn window & atomically commit to SQLite
            working_state.turn_count = next_turn_num
            working_state.last_narration = nar_out.text
            working_state.recent_turns.append(
                TurnSummary(
                    turn_number=next_turn_num,
                    player_input=player_input[:160],
                    actions=[r.model_dump(mode="json") for r in results],
                    narration=nar_out.text[:300],
                )
            )
            max_hist = max(1, self._settings.history_window_turns)
            if len(working_state.recent_turns) > max_hist:
                working_state.recent_turns = working_state.recent_turns[-max_hist:]

            after_public = working_state.to_public().model_dump(mode="json")
            total_ms = round((time.perf_counter() - turn_started) * 1000.0, 2)

            decisions = [r.model_dump(mode="json") for r in results]
            rejections = [r.reason for r in results if not r.valid]
            transition_summary = {
                k: {"from": before_public.get(k), "to": after_public.get(k)}
                for k in before_public
                if before_public.get(k) != after_public.get(k)
            }

            trace = TurnTrace(
                session_id=sid,
                turn_number=next_turn_num,
                player_input=player_input,
                model_id=parse_out.model,
                pipeline_mode=parse_out.mode,
                model_request_meta=parse_out.request_meta,
                raw_model_response=parse_out.raw_response,
                thinking_text=parse_out.thinking_text,
                parsed_actions=parsed_actions_dump,
                schema_validation={"valid": parse_out.schema_valid},
                needs_clarification=False,
                rule_engine_decisions=decisions,
                rejection_reasons=rejections,
                state_transition_summary=transition_summary,
                state_before=before_public,
                state_after=after_public,
                parser_latency_ms=parse_out.latency_ms,
                engine_latency_ms=engine_ms,
                narrator_latency_ms=nar_out.latency_ms,
                total_latency_ms=total_ms,
                narrator_meta={
                    "mode": nar_out.mode,
                    "model": nar_out.model,
                    "used_fallback": nar_out.used_fallback,
                    "error": nar_out.error_detail,
                    **nar_out.request_meta,
                },
            )

            self._repo.commit_turn(session_id=sid, state=working_state, trace=trace)
            self._emit_trace(trace, persist=False)

            return TurnExecutionOutput(
                narration=nar_out.text,
                actions=results,
                needs_clarification=False,
                state=working_state.to_public(),
                trace=trace,
            )

    def save_game(
        self,
        *,
        session_id: str,
        slot_name: str,
        narrative_history: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Save an active session into a named save slot."""
        sid = validate_identifier(session_id, "session_id")
        slot = validate_identifier(slot_name, "slot_name")
        with self._lock_for(sid):
            state = self._repo.get_session_state(sid, self._world)
            return self._repo.save_slot(
                slot_name=slot,
                source_session_id=sid,
                world=self._world,
                state=state,
                narrative_history=narrative_history,
            )

    def load_game(self, *, slot_name: str, session_id: str) -> dict[str, Any]:
        """Restore a named save slot into target session_id."""
        slot = validate_identifier(slot_name, "slot_name")
        sid = validate_identifier(session_id, "session_id")
        with self._lock_for(sid):
            loaded_state, history, saved_at = self._repo.load_slot(
                slot_name=slot,
                target_session_id=sid,
                world=self._world,
            )
            return {
                "slot_name": slot,
                "session_id": sid,
                "saved_at": saved_at,
                "state": loaded_state.to_public().model_dump(mode="json"),
                "narrative_history": history,
            }

    def list_saves(self) -> list[dict[str, Any]]:
        """List all saved slots."""
        return self._repo.list_saves()

    def delete_save(self, slot_name: str) -> None:
        """Delete a named save slot."""
        slot = validate_identifier(slot_name, "slot_name")
        self._repo.delete_save(slot)

    def _emit_trace(self, trace: TurnTrace, *, persist: bool) -> None:
        if persist:
            self._repo.record_trace_only(trace)
        self._trace_writer.write_line(trace.model_dump_json())
