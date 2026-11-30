"""Top-level deterministic game engine executor."""

from __future__ import annotations

from app.domain.actions import (
    ActionExecutionResult,
    DropAction,
    GameAction,
    InventoryAction,
    LookAction,
    MoveAction,
    TakeAction,
    TalkAction,
    TradeAction,
    UseAction,
)
from app.domain.invariants import InvariantChecker
from app.domain.models import WorldDefinition
from app.domain.state import GameState
from app.engine.inventory import execute_drop, execute_inventory, execute_look, execute_take
from app.engine.items import execute_use
from app.engine.movement import execute_move
from app.engine.outcomes import EngineTurnOutcome
from app.engine.trading import execute_talk, execute_trade


class GameEngine:
    """Deterministic rule engine executing candidate actions on isolated state copies."""

    def execute_actions(
        self,
        state: GameState,
        world: WorldDefinition,
        actions: list[GameAction],
    ) -> EngineTurnOutcome:
        """Execute actions sequentially against an isolated state copy.

        Stops immediately after the first invalid action or upon reaching a terminal
        state (won/lost). Verifies state invariants after every valid action.
        """
        working = state.isolated_copy()

        if working.status != "playing":
            return EngineTurnOutcome(
                new_state=working,
                results=[],
                halted_on_invalid=False,
                already_terminal=True,
                terminal_narration=None,
                state_changed=False,
            )

        results: list[ActionExecutionResult] = []
        halted = False
        terminal_narration: str | None = None
        before_snapshot = state.model_dump(mode="python")

        for action in actions:
            result, term_text = self._dispatch_single(working, world, action)
            results.append(result)

            if not result.valid:
                halted = True
                break

            InvariantChecker.verify(working, world)

            if term_text is not None:
                terminal_narration = term_text

            if working.status != "playing":
                break

        InvariantChecker.verify(working, world)
        after_snapshot = working.model_dump(mode="python")

        return EngineTurnOutcome(
            new_state=working,
            results=results,
            halted_on_invalid=halted,
            already_terminal=False,
            terminal_narration=terminal_narration,
            state_changed=(before_snapshot != after_snapshot),
        )

    @staticmethod
    def _dispatch_single(
        state: GameState,
        world: WorldDefinition,
        action: GameAction,
    ) -> tuple[ActionExecutionResult, str | None]:
        if isinstance(action, MoveAction):
            return execute_move(state, world, action)
        if isinstance(action, TakeAction):
            return execute_take(state, world, action), None
        if isinstance(action, DropAction):
            return execute_drop(state, world, action), None
        if isinstance(action, UseAction):
            return execute_use(state, world, action)
        if isinstance(action, TalkAction):
            return execute_talk(state, world, action)
        if isinstance(action, TradeAction):
            return execute_trade(state, world, action)
        if isinstance(action, LookAction):
            return execute_look(state, world, action), None
        if isinstance(action, InventoryAction):
            return execute_inventory(state, world, action), None
        raise TypeError(f"Unsupported action instance: {type(action)!r}")
