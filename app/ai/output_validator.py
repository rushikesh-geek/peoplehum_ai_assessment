"""Strict schema validation and safe entity canonicalization for AI parser outputs."""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.domain.actions import (
    DropAction,
    GameAction,
    LookAction,
    MoveAction,
    TakeAction,
    TalkAction,
    TradeAction,
    UseAction,
)
from app.domain.exceptions import ModelOutputError
from app.domain.models import WorldDefinition
from app.engine.rules import DIRECTION_ALIASES

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", flags=re.DOTALL | re.IGNORECASE)
_UNRESOLVED_PLACEHOLDERS = {
    "it",
    "this",
    "that",
    "them",
    "they",
    "something",
    "someone",
    "anything",
    "anyone",
    "somewhere",
    "anywhere",
    "thing",
    "object",
}


class ParserResponseModel(BaseModel):
    """Strict structured parser output contract forbidding extra fields."""

    model_config = ConfigDict(extra="forbid")

    needs_clarification: bool = False
    clarification_question: str | None = Field(default=None, max_length=300)
    unsupported_intent: bool = False
    unsupported_reason: str | None = Field(default=None, max_length=300)
    actions: list[GameAction] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_consistency(self) -> "ParserResponseModel":
        if self.needs_clarification:
            if not self.clarification_question or not self.clarification_question.strip():
                raise ValueError("clarification_question must be non-empty when needs_clarification=true.")
            if self.actions:
                raise ValueError("actions must be empty when needs_clarification=true.")
        if self.unsupported_intent and self.actions:
            raise ValueError("actions must be empty when unsupported_intent=true.")
        return self


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract and decode a single JSON object from cleaned LLM output."""
    stripped = text.strip()
    fence_match = _FENCE_RE.search(stripped)
    if fence_match:
        stripped = fence_match.group(1).strip()

    if not stripped.startswith("{"):
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start != -1 and end > start:
            stripped = stripped[start : end + 1]

    try:
        parsed = json.loads(stripped)
    except ValueError as exc:
        raise ModelOutputError(f"Parser output is not valid JSON: {exc}") from exc

    if not isinstance(parsed, dict):
        raise ModelOutputError("Parser JSON root must be an object.")
    return parsed


def _canonicalize_item_ref(raw: str, world: WorldDefinition) -> str:
    cleaned = raw.strip().lower()
    if cleaned in world.items:
        return cleaned
    matches: list[str] = []
    for item_id, item in world.items.items():
        candidates = [item_id.lower(), item.name.lower(), *(a.lower() for a in item.aliases)]
        if cleaned in candidates:
            matches.append(item_id)
    if len(matches) == 1:
        return matches[0]
    return raw.strip()


def _canonicalize_npc_ref(raw: str, world: WorldDefinition) -> str:
    cleaned = raw.strip().lower()
    if cleaned in world.npcs:
        return cleaned
    matches: list[str] = []
    for npc_id, npc in world.npcs.items():
        candidates = [npc_id.lower(), npc.name.lower(), *(a.lower() for a in npc.aliases)]
        if cleaned in candidates:
            matches.append(npc_id)
    if len(matches) == 1:
        return matches[0]
    return raw.strip()


def _canonicalize_action(action: GameAction, world: WorldDefinition) -> GameAction:
    if isinstance(action, MoveAction):
        d = action.direction.strip().lower()
        return MoveAction(direction=DIRECTION_ALIASES.get(d, d))
    if isinstance(action, TakeAction):
        return TakeAction(item=_canonicalize_item_ref(action.item, world))
    if isinstance(action, DropAction):
        return DropAction(item=_canonicalize_item_ref(action.item, world))
    if isinstance(action, UseAction):
        target = action.target
        if target:
            t_low = target.strip().lower()
            t_canon = DIRECTION_ALIASES.get(t_low, t_low)
            if t_canon != t_low:
                target = t_canon
            else:
                item_cand = _canonicalize_item_ref(target, world)
                npc_cand = _canonicalize_npc_ref(target, world)
                if item_cand in world.items:
                    target = item_cand
                elif npc_cand in world.npcs:
                    target = npc_cand
        return UseAction(item=_canonicalize_item_ref(action.item, world), target=target)
    if isinstance(action, TalkAction):
        return TalkAction(npc=_canonicalize_npc_ref(action.npc, world), topic=action.topic)
    if isinstance(action, TradeAction):
        return TradeAction(
            npc=_canonicalize_npc_ref(action.npc, world),
            operation=action.operation,
            item=_canonicalize_item_ref(action.item, world),
            quantity=action.quantity,
        )
    if isinstance(action, LookAction):
        if action.target is None:
            return action
        t_low = action.target.strip().lower()
        target = DIRECTION_ALIASES.get(t_low, t_low)
        item_cand = _canonicalize_item_ref(action.target, world)
        npc_cand = _canonicalize_npc_ref(action.target, world)
        if item_cand in world.items:
            target = item_cand
        elif npc_cand in world.npcs:
            target = npc_cand
        return LookAction(target=target)
    return action


def validate_parser_output(
    raw_cleaned_text: str,
    world: WorldDefinition,
    *,
    max_actions: int,
) -> ParserResponseModel:
    """Parse, strictly validate, and canonicalize LLM parser output."""
    obj = extract_json_object(raw_cleaned_text)
    try:
        parsed = ParserResponseModel.model_validate(obj)
    except ValidationError as exc:
        raise ModelOutputError(f"Parser JSON failed strict schema validation: {exc}") from exc

    if len(parsed.actions) > max_actions:
        raise ModelOutputError(
            f"Parser proposed {len(parsed.actions)} actions, exceeding limit {max_actions}."
        )

    canonical_actions = [_canonicalize_action(a, world) for a in parsed.actions]
    for act in canonical_actions:
        for attr in ("item", "target", "direction"):
            val = getattr(act, attr, None)
            if isinstance(val, str):
                low = val.strip().lower()
                if (
                    low in _UNRESOLVED_PLACEHOLDERS
                    and low not in world.items
                    and low not in world.npcs
                ):
                    raise ModelOutputError(
                        f"Unresolved pronoun or placeholder '{val}' in action '{act.type.value}'; "
                        "resolve to a concrete world entity or set needs_clarification=true with actions=[]."
                    )
    return parsed.model_copy(update={"actions": canonical_actions})
