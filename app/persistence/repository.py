"""Transactional SQLite repository for game sessions, saves, and traces."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session, sessionmaker

from app.domain.exceptions import SaveLoadError, SessionNotFoundError
from app.domain.invariants import InvariantChecker
from app.domain.models import WorldDefinition
from app.domain.state import GameState
from app.observability.tracing import TurnTrace
from app.persistence.database import GameSessionRow, SavedGameRow, TurnTraceRow


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SessionRepository:
    """Encapsulates atomic database reads and writes for LANTERN."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def upsert_session(
        self,
        *,
        session_id: str,
        world: WorldDefinition,
        state: GameState,
    ) -> None:
        """Create or reset a persisted game session atomically."""
        now = _utc_now()
        serialized = state.model_dump_json()
        with self._session_factory() as db:
            with db.begin():
                existing = db.get(GameSessionRow, session_id)
                if existing is None:
                    row = GameSessionRow(
                        session_id=session_id,
                        world_title=world.metadata.title,
                        room=state.room,
                        health=state.health,
                        coins=state.coins,
                        status=state.status,
                        inventory_json=json.dumps(state.inventory),
                        flags_json=json.dumps(state.flags),
                        unlocked_doors_json=json.dumps(state.unlocked_doors),
                        full_state_json=serialized,
                        created_at=now,
                        updated_at=now,
                    )
                    db.add(row)
                else:
                    existing.world_title = world.metadata.title
                    existing.room = state.room
                    existing.health = state.health
                    existing.coins = state.coins
                    existing.status = state.status
                    existing.inventory_json = json.dumps(state.inventory)
                    existing.flags_json = json.dumps(state.flags)
                    existing.unlocked_doors_json = json.dumps(state.unlocked_doors)
                    existing.full_state_json = serialized
                    existing.updated_at = now
                    # Clear old traces when resetting the exact same session ID for a New Game
                    old_traces = db.scalars(
                        select(TurnTraceRow).where(TurnTraceRow.session_id == session_id)
                    ).all()
                    for tr in old_traces:
                        db.delete(tr)

    def get_session_state(self, session_id: str, world: WorldDefinition) -> GameState:
        """Load and verify GameState for an existing session."""
        with self._session_factory() as db:
            row = db.get(GameSessionRow, session_id)
            if row is None:
                raise SessionNotFoundError(f"Unknown session_id '{session_id}'.")
            state = GameState.model_validate_json(row.full_state_json)
            InvariantChecker.verify(state, world)
            return state

    def commit_turn(
        self,
        *,
        session_id: str,
        state: GameState,
        trace: TurnTrace,
    ) -> None:
        """Atomically persist updated session state and turn trace in one transaction."""
        now = _utc_now()
        serialized_state = state.model_dump_json()
        serialized_trace = trace.model_dump_json()
        with self._session_factory() as db:
            with db.begin():
                row = db.get(GameSessionRow, session_id)
                if row is None:
                    raise SessionNotFoundError(f"Unknown session_id '{session_id}'.")
                row.room = state.room
                row.health = state.health
                row.coins = state.coins
                row.status = state.status
                row.inventory_json = json.dumps(state.inventory)
                row.flags_json = json.dumps(state.flags)
                row.unlocked_doors_json = json.dumps(state.unlocked_doors)
                row.full_state_json = serialized_state
                row.updated_at = now

                db.add(
                    TurnTraceRow(
                        turn_id=trace.turn_id,
                        session_id=session_id,
                        turn_number=trace.turn_number,
                        trace_json=serialized_trace,
                        created_at=trace.timestamp_utc,
                    )
                )

    def record_trace_only(self, trace: TurnTrace) -> None:
        """Persist a turn trace without modifying GameSessionRow (e.g. clarification or 503)."""
        with self._session_factory() as db:
            with db.begin():
                db.add(
                    TurnTraceRow(
                        turn_id=trace.turn_id,
                        session_id=trace.session_id,
                        turn_number=trace.turn_number,
                        trace_json=trace.model_dump_json(),
                        created_at=trace.timestamp_utc,
                    )
                )

    def get_recent_traces(self, session_id: str, limit: int = 20) -> list[TurnTrace]:
        """Return recent TurnTrace records ordered newest first."""
        with self._session_factory() as db:
            rows = db.scalars(
                select(TurnTraceRow)
                .where(TurnTraceRow.session_id == session_id)
                .order_by(desc(TurnTraceRow.created_at))
                .limit(limit)
            ).all()
            return [TurnTrace.model_validate_json(r.trace_json) for r in rows]

    def save_slot(
        self,
        *,
        slot_name: str,
        source_session_id: str,
        world: WorldDefinition,
        state: GameState,
        narrative_history: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Create or overwrite a named save slot from an existing session state."""
        now = _utc_now()
        serialized_state = state.model_dump_json()
        serialized_history = json.dumps(narrative_history, ensure_ascii=False)
        with self._session_factory() as db:
            with db.begin():
                existing = db.get(SavedGameRow, slot_name)
                if existing is None:
                    row = SavedGameRow(
                        slot_name=slot_name,
                        source_session_id=source_session_id,
                        world_title=world.metadata.title,
                        room=state.room,
                        status=state.status,
                        health=state.health,
                        coins=state.coins,
                        turn_count=state.turn_count,
                        full_state_json=serialized_state,
                        narrative_history_json=serialized_history,
                        created_at=now,
                    )
                    db.add(row)
                else:
                    existing.source_session_id = source_session_id
                    existing.world_title = world.metadata.title
                    existing.room = state.room
                    existing.status = state.status
                    existing.health = state.health
                    existing.coins = state.coins
                    existing.turn_count = state.turn_count
                    existing.full_state_json = serialized_state
                    existing.narrative_history_json = serialized_history
                    existing.created_at = now
        return {
            "slot_name": slot_name,
            "source_session_id": source_session_id,
            "room": state.room,
            "status": state.status,
            "health": state.health,
            "coins": state.coins,
            "turn_count": state.turn_count,
            "created_at": now,
        }

    def load_slot(
        self,
        *,
        slot_name: str,
        target_session_id: str,
        world: WorldDefinition,
    ) -> tuple[GameState, list[dict[str, Any]], str]:
        """Load and verify a named save slot into target_session_id."""
        with self._session_factory() as db:
            save_row = db.get(SavedGameRow, slot_name)
            if save_row is None:
                raise SaveLoadError(f"Save slot '{slot_name}' does not exist.")
            try:
                loaded_state = GameState.model_validate_json(save_row.full_state_json)
                InvariantChecker.verify(loaded_state, world)
                history = json.loads(save_row.narrative_history_json)
            except Exception as exc:
                raise SaveLoadError(f"Saved game '{slot_name}' failed integrity check: {exc}") from exc

        self.upsert_session(session_id=target_session_id, world=world, state=loaded_state)
        return loaded_state, history, save_row.created_at

    def list_saves(self) -> list[dict[str, Any]]:
        """List saved slots ordered newest first."""
        with self._session_factory() as db:
            rows = db.scalars(select(SavedGameRow).order_by(desc(SavedGameRow.created_at))).all()
            return [
                {
                    "slot_name": r.slot_name,
                    "source_session_id": r.source_session_id,
                    "world_title": r.world_title,
                    "room": r.room,
                    "status": r.status,
                    "health": r.health,
                    "coins": r.coins,
                    "turn_count": r.turn_count,
                    "created_at": r.created_at,
                }
                for r in rows
            ]

    def delete_save(self, slot_name: str) -> None:
        """Delete a named save slot or raise SaveLoadError if missing."""
        with self._session_factory() as db:
            with db.begin():
                row = db.get(SavedGameRow, slot_name)
                if row is None:
                    raise SaveLoadError(f"Save slot '{slot_name}' does not exist.")
                db.delete(row)
