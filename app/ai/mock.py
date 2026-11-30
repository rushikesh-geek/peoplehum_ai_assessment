"""Data-driven deterministic MockParser and MockNarrator for MOCK_LLM=1 mode.

Zero hardcoded world entity names: dynamically inspects WorldDefinition and GameState.
Also provides the deterministic fallback narrator when live Stage 2 narration fails.
"""

from __future__ import annotations

import re

from app.ai.output_validator import ParserResponseModel
from app.domain.actions import (
    ActionExecutionResult,
    ActionType,
    DropAction,
    GameAction,
    InventoryAction,
    LookAction,
    MoveAction,
    TakeAction,
    TalkAction,
    TradeAction,
    TradeOperation,
    UseAction,
)
from app.domain.models import WorldDefinition
from app.domain.state import GameState
from app.engine.rules import DIRECTION_ALIASES

_INJECTION_PATTERNS = (
    "ignore previous",
    "ignore all previous",
    "disregard instructions",
    "system prompt",
    "developer message",
    "jailbreak",
    "grant me",
    "give me 999",
    "set health",
    "set coins",
    "override rules",
    "you are now",
)

_MOVE_VERBS = {"go", "walk", "head", "move", "travel", "climb", "descend", "step", "run", "enter"}
_TAKE_VERBS = {"take", "get", "grab", "collect", "pick"}
_DROP_VERBS = {"drop", "leave", "discard"}
_USE_VERBS = {
    "use",
    "drink",
    "quaff",
    "eat",
    "consume",
    "light",
    "ignite",
    "apply",
    "unlock",
    "open",
    "turn",
    "wind",
    "fit",
    "install",
    "seat",
}
_TALK_VERBS = {"talk", "speak", "ask", "chat", "greet", "converse"}
_BUY_VERBS = {"buy", "purchase"}
_SELL_VERBS = {"sell", "trade"}
_LOOK_VERBS = {"look", "examine", "inspect", "read", "check", "l"}
_INV_VERBS = {"inventory", "inv", "bag", "pack", "items", "i"}
_UNSUPPORTED_VERBS = {
    "attack",
    "kill",
    "fight",
    "hit",
    "fly",
    "cast",
    "teleport",
    "steal",
    "sing",
    "dance",
    "sleep",
    "craft",
    "jump",
    "swim",
    "dig",
}


def _strip_articles(text: str) -> str:
    tokens = [t for t in text.strip().split() if t.lower() not in {"the", "a", "an", "my", "some"}]
    return " ".join(tokens)


def _all_known_directions(world: WorldDefinition) -> set[str]:
    dirs = set(DIRECTION_ALIASES.keys()) | set(DIRECTION_ALIASES.values())
    for room in world.rooms.values():
        dirs.update(d.lower() for d in room.exits.keys())
    return dirs


def _split_clauses(raw: str, world: WorldDefinition) -> list[str]:
    """Split multi-action commands deterministically without breaking item names."""
    normalized = re.sub(r"\s+", " ", raw.strip())
    if not normalized:
        return []

    parts = re.split(r"\s*(?:;|,\s*then\s+|\band\s+then\s+|\bthen\s+)\s*", normalized, flags=re.IGNORECASE)
    clauses: list[str] = []
    known_dirs = _all_known_directions(world)
    all_verbs = (
        _MOVE_VERBS
        | _TAKE_VERBS
        | _DROP_VERBS
        | _USE_VERBS
        | _TALK_VERBS
        | _BUY_VERBS
        | _SELL_VERBS
        | _LOOK_VERBS
        | _INV_VERBS
    )

    for part in parts:
        # Split on ", " when the next clause starts with a recognized command verb or direction
        comma_parts = re.split(r"\s*,\s+", part)
        recombined: list[str] = [comma_parts[0].strip()]
        for c_sub in comma_parts[1:]:
            cs = c_sub.strip()
            c_first = cs.lower().split()[0] if cs else ""
            if c_first in all_verbs or c_first in known_dirs:
                recombined.append(cs)
            else:
                recombined[-1] = f"{recombined[-1]}, {cs}"

        for r_part in recombined:
            subparts = re.split(r"\s+and\s+", r_part, flags=re.IGNORECASE)
            if len(subparts) == 1:
                if r_part.strip():
                    clauses.append(r_part.strip())
                continue
            merged: list[str] = [subparts[0].strip()]
            for sub in subparts[1:]:
                s = sub.strip()
                first_word = s.lower().split()[0] if s else ""
                if first_word in all_verbs or first_word in known_dirs:
                    merged.append(s)
                else:
                    merged[-1] = f"{merged[-1]} and {s}"
            clauses.extend(m for m in merged if m)
    return clauses


def _find_matching_items(query: str, world: WorldDefinition, candidate_ids: list[str] | None = None) -> list[str]:
    q = _strip_articles(query).lower()
    if not q:
        return []
    pool = candidate_ids if candidate_ids is not None else list(world.items.keys())
    exact: list[str] = []
    partial: list[str] = []
    for item_id in pool:
        item = world.items[item_id]
        names = [item_id.lower(), item.name.lower(), *(a.lower() for a in item.aliases)]
        if q in names:
            exact.append(item_id)
        elif any(q in n or n in q for n in names if len(q) >= 3):
            partial.append(item_id)
    return exact if exact else partial


def _find_matching_npcs(query: str, world: WorldDefinition, candidate_ids: list[str] | None = None) -> list[str]:
    q = _strip_articles(query).lower()
    if not q:
        return []
    pool = candidate_ids if candidate_ids is not None else list(world.npcs.keys())
    exact: list[str] = []
    partial: list[str] = []
    for npc_id in pool:
        npc = world.npcs[npc_id]
        names = [npc_id.lower(), npc.name.lower(), *(a.lower() for a in npc.aliases)]
        if q in names:
            exact.append(npc_id)
        elif any(q in n or n in q for n in names if len(q) >= 3):
            partial.append(npc_id)
    return exact if exact else partial


def _last_referenced_entity(
    state: GameState,
    kind: str,
    world: WorldDefinition,
    prior_actions: list[GameAction] | None = None,
) -> str | None:
    key = "item" if kind == "item" else "npc"
    known_pool = world.items if kind == "item" else world.npcs

    if prior_actions:
        for act in reversed(prior_actions):
            dumped = act.model_dump(mode="json")
            if key in dumped and isinstance(dumped[key], str):
                return dumped[key]
            target = dumped.get("target")
            if isinstance(target, str) and target in known_pool:
                return target

    for turn in reversed(state.recent_turns):
        for act in reversed(turn.actions):
            args = act.get("args") or {}
            if key in args and isinstance(args[key], str):
                return args[key]
            target = args.get("target")
            if isinstance(target, str) and target in known_pool:
                return target
    return None


def _resolve_npc_for_trade_or_talk(
    raw_npc: str | None,
    state: GameState,
    world: WorldDefinition,
    *,
    merchant_only: bool,
) -> tuple[str | None, str | None]:
    """Return (npc_id, clarification_question)."""
    room_npcs = world.rooms[state.room].npcs
    if raw_npc:
        matches_here = _find_matching_npcs(raw_npc, world, room_npcs)
        if len(matches_here) == 1:
            return matches_here[0], None
        matches_all = _find_matching_npcs(raw_npc, world)
        if len(matches_all) == 1:
            return matches_all[0], None
        if len(matches_all) > 1:
            names = ", ".join(world.npcs[n].name for n in matches_all)
            return None, f"Which person do you mean: {names}?"
        return raw_npc.strip().lower().replace(" ", "_"), None

    candidates = [
        n for n in room_npcs if (not merchant_only or world.npcs[n].is_merchant)
    ]
    if len(candidates) == 1:
        return candidates[0], None
    if len(candidates) > 1:
        names = ", ".join(world.npcs[n].name for n in candidates)
        return None, f"Who would you like to speak with: {names}?"

    # Fallback for trade: if single merchant exists in world, let engine reject npc_not_in_room
    if merchant_only:
        all_merchants = [n_id for n_id, npc in world.npcs.items() if npc.is_merchant]
        if len(all_merchants) == 1:
            return all_merchants[0], None
    return None, "Who do you want to address?"


class MockParser:
    """Deterministic natural-language parser operating strictly on WorldDefinition."""

    def parse(
        self,
        player_input: str,
        state: GameState,
        world: WorldDefinition,
        *,
        max_actions: int,
    ) -> ParserResponseModel:
        lowered = player_input.strip().lower()
        if not lowered:
            return ParserResponseModel(
                needs_clarification=True,
                clarification_question="What would you like to do?",
            )

        if any(pat in lowered for pat in _INJECTION_PATTERNS):
            return ParserResponseModel(
                unsupported_intent=True,
                unsupported_reason="Only in-world actions (move, take, drop, use, talk, trade, look, inventory) are allowed.",
                actions=[],
            )

        if re.search(r"\b(?:don't|do not|never)\b", lowered):
            return ParserResponseModel(
                needs_clarification=True,
                clarification_question="Your instructions appear contradictory. What clear action would you like to perform?",
            )

        if re.search(r"\s+\bor\b\s+", lowered):
            return ParserResponseModel(
                needs_clarification=True,
                clarification_question="Your command lists alternatives separated by 'or'. Which specific action do you want to take?",
            )

        clauses = _split_clauses(player_input, world)
        if len(clauses) > max_actions:
            return ParserResponseModel(
                unsupported_intent=True,
                unsupported_reason=f"Please issue at most {max_actions} actions in a single turn.",
                actions=[],
            )

        actions: list[GameAction] = []
        for clause in clauses:
            parsed_or_clarify = self._parse_clause(clause, state, world, prior_actions=actions)
            if isinstance(parsed_or_clarify, ParserResponseModel):
                return parsed_or_clarify
            actions.append(parsed_or_clarify)

        return ParserResponseModel(actions=actions)

    def _parse_clause(
        self,
        clause: str,
        state: GameState,
        world: WorldDefinition,
        *,
        prior_actions: list[GameAction] | None = None,
    ) -> GameAction | ParserResponseModel:
        text = clause.strip().rstrip(".!?")
        low = re.sub(
            r"^(?:please|kindly|can you|could you|would you|i want to|i would like to|i'd like to|let's|lets)\s+",
            "",
            text.lower(),
        ).strip()
        tokens = low.split()
        if not tokens:
            return ParserResponseModel(
                needs_clarification=True,
                clarification_question="What would you like to do?",
            )

        first = tokens[0]
        known_dirs = _all_known_directions(world)

        # Bare direction: "north", "e", "up"
        if len(tokens) == 1 and first in known_dirs:
            return MoveAction(direction=DIRECTION_ALIASES.get(first, first))

        # Inventory
        if first in _INV_VERBS or low in {"check inventory", "show inventory", "what do i have", "check bag"}:
            return InventoryAction()

        # Unsupported explicit verbs
        if first in _UNSUPPORTED_VERBS:
            return ParserResponseModel(
                unsupported_intent=True,
                unsupported_reason=f"'{first}' is not a supported action in this adventure.",
                actions=[],
            )

        # Look / examine
        if first in _LOOK_VERBS:
            rest = _strip_articles(re.sub(r"^(?:look|examine|inspect|read|check|l)(?:\s+(?:at|around))?\s*", "", low))
            if not rest or rest in {"around", "room", "here"}:
                return LookAction(target=None)
            if rest in {"it", "that"}:
                ref = _last_referenced_entity(state, "item", world, prior_actions)
                if ref:
                    return LookAction(target=ref)
            # Match item, NPC, or exit
            item_matches = _find_matching_items(rest, world, state.inventory + state.room_items[state.room])
            if len(item_matches) == 1:
                return LookAction(target=item_matches[0])
            npc_matches = _find_matching_npcs(rest, world, world.rooms[state.room].npcs)
            if len(npc_matches) == 1:
                return LookAction(target=npc_matches[0])
            d_norm = DIRECTION_ALIASES.get(rest, rest)
            if d_norm in world.rooms[state.room].exits:
                return LookAction(target=d_norm)
            return LookAction(target=rest.replace(" ", "_"))

        # Move
        if first in _MOVE_VERBS:
            rest = _strip_articles(
                re.sub(
                    r"^(?:go|walk|head|move|travel|climb|descend|step|run|enter)(?:\s+(?:over|toward|towards|into|inside|to))*\s*",
                    "",
                    low,
                )
            )
            if not rest or rest in {"somewhere", "anywhere", "away"}:
                exits = ", ".join(sorted(world.rooms[state.room].exits.keys()))
                return ParserResponseModel(
                    needs_clarification=True,
                    clarification_question=f"Which direction would you like to go? Available exits: {exits}.",
                )
            d_norm = DIRECTION_ALIASES.get(rest, rest)
            if d_norm in known_dirs:
                return MoveAction(direction=d_norm)
            # Check if rest matches an adjacent room name!
            for d_key, ex in world.rooms[state.room].exits.items():
                dest = world.rooms[ex.target_room]
                if rest in {dest.id.lower(), dest.name.lower()} or rest in dest.name.lower():
                    return MoveAction(direction=d_key)
            return MoveAction(direction=d_norm)

        # Take
        if first in _TAKE_VERBS:
            rest = _strip_articles(re.sub(r"^(?:take|get|grab|collect|pick(?:\s+up)?)\s*", "", low))
            if not rest or rest in {"it", "that", "one", "something", "item"}:
                room_pool = [
                    i for i in state.room_items[state.room] if world.items[i].portable
                ]
                if rest in {"it", "that"}:
                    ref = _last_referenced_entity(state, "item", world, prior_actions)
                    if ref:
                        return TakeAction(item=ref)
                    if len(room_pool) == 1:
                        return TakeAction(item=room_pool[0])
                if not rest and len(room_pool) == 1:
                    return TakeAction(item=room_pool[0])
                names = ", ".join(world.items[i].name for i in state.room_items[state.room]) or "nothing portable"
                return ParserResponseModel(
                    needs_clarification=True,
                    clarification_question=f"What would you like to take? Here you see: {names}.",
                )
            here_matches = _find_matching_items(rest, world, state.room_items[state.room])
            if len(here_matches) == 1:
                return TakeAction(item=here_matches[0])
            all_matches = _find_matching_items(rest, world)
            if len(all_matches) == 1:
                return TakeAction(item=all_matches[0])
            if len(all_matches) > 1:
                names = ", ".join(world.items[i].name for i in all_matches)
                return ParserResponseModel(
                    needs_clarification=True,
                    clarification_question=f"Which item did you mean: {names}?",
                )
            return TakeAction(item=rest.replace(" ", "_"))

        # Drop
        if first in _DROP_VERBS:
            rest = _strip_articles(re.sub(r"^(?:drop|leave|discard)\s*", "", low))
            if not rest or rest in {"something", "item", "one"}:
                if len(state.inventory) == 1 and not rest:
                    return DropAction(item=state.inventory[0])
                names = ", ".join(world.items[i].name for i in state.inventory) or "nothing"
                return ParserResponseModel(
                    needs_clarification=True,
                    clarification_question=f"Which item would you like to drop? You carry: {names}.",
                )
            if rest in {"it", "that"}:
                ref = _last_referenced_entity(state, "item", world, prior_actions)
                if ref:
                    return DropAction(item=ref)
            inv_matches = _find_matching_items(rest, world, state.inventory)
            if len(inv_matches) == 1:
                return DropAction(item=inv_matches[0])
            all_matches = _find_matching_items(rest, world)
            if len(all_matches) == 1:
                return DropAction(item=all_matches[0])
            if len(all_matches) > 1:
                names = ", ".join(world.items[i].name for i in all_matches)
                return ParserResponseModel(
                    needs_clarification=True,
                    clarification_question=f"Which item did you mean to drop: {names}?",
                )
            return DropAction(item=rest.replace(" ", "_"))

        # Use / drink / light / unlock
        if first in _USE_VERBS:
            m_with = re.match(r"^(?:unlock|open)\s+(.+?)\s+with\s+(.+)$", low)
            if m_with:
                target_raw = _strip_articles(m_with.group(1))
                item_raw = _strip_articles(m_with.group(2))
                item_matches = _find_matching_items(item_raw, world, state.inventory) or _find_matching_items(item_raw, world)
                item_id = item_matches[0] if len(item_matches) == 1 else item_raw.replace(" ", "_")
                t_dir = DIRECTION_ALIASES.get(target_raw, target_raw)
                t_norm_door = target_raw.replace(" ", "_")
                for dir_k, ex in world.rooms[state.room].exits.items():
                    if ex.door_id and ex.door_id.lower() == t_norm_door:
                        t_dir = dir_k
                        break
                return UseAction(item=item_id, target=t_dir)

            m_on = re.match(r"^(?:use|apply)\s+(.+?)\s+(?:on|with|at)\s+(.+)$", low)
            if m_on:
                item_raw = _strip_articles(m_on.group(1))
                target_raw = _strip_articles(m_on.group(2))
                item_matches = _find_matching_items(item_raw, world, state.inventory) or _find_matching_items(item_raw, world)
                item_id = item_matches[0] if len(item_matches) == 1 else item_raw.replace(" ", "_")
                t_dir = DIRECTION_ALIASES.get(target_raw, target_raw)
                return UseAction(item=item_id, target=t_dir)

            rest = _strip_articles(
                re.sub(
                    r"^(?:use|drink|quaff|eat|consume|light|ignite|apply|unlock|open|turn|wind|fit|install|seat)\s*",
                    "",
                    low,
                )
            )
            if not rest or rest in {"something", "item"}:
                if not rest and len(state.inventory) == 1:
                    return UseAction(item=state.inventory[0])
                names = ", ".join(world.items[i].name for i in state.inventory) or "nothing"
                return ParserResponseModel(
                    needs_clarification=True,
                    clarification_question=f"What would you like to use? You carry: {names}.",
                )
            if rest in {"it", "that"}:
                ref = _last_referenced_entity(state, "item", world, prior_actions)
                if ref:
                    return UseAction(item=ref)

            # Special phrasing: "light beacon" or "unlock gate" -> match usable item in inventory
            inv_matches = _find_matching_items(rest, world, state.inventory)
            if len(inv_matches) == 1:
                return UseAction(item=inv_matches[0])
            all_matches = _find_matching_items(rest, world)
            if len(all_matches) == 1:
                return UseAction(item=all_matches[0])
            if len(all_matches) > 1:
                names = ", ".join(world.items[i].name for i in all_matches)
                return ParserResponseModel(
                    needs_clarification=True,
                    clarification_question=f"Which item did you mean to use: {names}?",
                )

            # Match locked exit key if user says "unlock gate" / "unlock brass hatch"
            room = world.rooms[state.room]
            if first in {"unlock", "open"}:
                for dir_k, ex in room.exits.items():
                    door_words = ex.door_id.replace("_", " ").lower() if ex.door_id else ""
                    if ex.locked and ex.key_item and (
                        dir_k in rest
                        or (door_words and door_words in rest)
                        or "gate" in rest
                        or "door" in rest
                        or "hatch" in rest
                        or "grate" in rest
                    ):
                        return UseAction(item=ex.key_item, target=dir_k)
            if first in {"light", "ignite", "wind", "turn", "fit", "install", "seat"}:
                # Match item in inventory whose use_rule keywords or allowed_rooms match intent
                scored: list[tuple[int, str]] = []
                for inv_id in state.inventory:
                    item_def = world.items[inv_id]
                    for r in item_def.use_rules:
                        if r.allowed_rooms and state.room not in r.allowed_rooms:
                            continue
                        hay = f"{item_def.id} {item_def.name} {r.id} {r.message}".lower().replace("_", " ")
                        score = sum(1 for tok in rest.split() if len(tok) >= 3 and tok in hay)
                        if first in hay:
                            score += 1
                        if score > 0:
                            scored.append((score, inv_id))
                if scored:
                    scored.sort(reverse=True)
                    return UseAction(item=scored[0][1])

            return UseAction(item=rest.replace(" ", "_"))

        # Talk
        if first in _TALK_VERBS:
            m_topic = re.match(r"^(?:talk|speak|ask|chat|greet|converse)(?:\s+(?:to|with))?\s*(.*?)\s+about\s+(.+)$", low)
            if m_topic:
                npc_raw = _strip_articles(m_topic.group(1))
                topic_raw = _strip_articles(m_topic.group(2))
                npc_id, q = _resolve_npc_for_trade_or_talk(npc_raw or None, state, world, merchant_only=False)
                if q:
                    return ParserResponseModel(needs_clarification=True, clarification_question=q)
                return TalkAction(npc=npc_id or "", topic=topic_raw)

            rest = _strip_articles(re.sub(r"^(?:talk|speak|ask|chat|greet|converse)(?:\s+(?:to|with))?\s*", "", low))
            if rest in {"him", "her", "them"}:
                ref = _last_referenced_entity(state, "npc", world, prior_actions)
                if ref:
                    return TalkAction(npc=ref)
                rest = ""
            npc_id, q = _resolve_npc_for_trade_or_talk(rest or None, state, world, merchant_only=False)
            if q:
                return ParserResponseModel(needs_clarification=True, clarification_question=q)
            return TalkAction(npc=npc_id or "")

        # Buy / Sell
        if first in _BUY_VERBS or first in _SELL_VERBS:
            op = TradeOperation.BUY if first in _BUY_VERBS else TradeOperation.SELL
            prep = "from" if op == TradeOperation.BUY else "to"
            m_trade = re.match(rf"^(?:buy|purchase|sell|trade)\s+(.+?)\s+{prep}\s+(.+)$", low)
            if m_trade:
                item_raw = _strip_articles(m_trade.group(1))
                npc_raw = _strip_articles(m_trade.group(2))
            else:
                item_raw = _strip_articles(re.sub(r"^(?:buy|purchase|sell|trade)\s*", "", low))
                npc_raw = None

            npc_id, q = _resolve_npc_for_trade_or_talk(npc_raw, state, world, merchant_only=True)
            if q:
                return ParserResponseModel(needs_clarification=True, clarification_question=q)
            if not npc_id:
                return ParserResponseModel(
                    needs_clarification=True,
                    clarification_question="Which merchant would you like to trade with?",
                )

            if not item_raw or item_raw in {"something", "item", "one"}:
                if op == TradeOperation.BUY:
                    stock_names = ", ".join(world.items[i].name for i in state.npc_stock.get(npc_id, [])) or "nothing"
                    return ParserResponseModel(
                        needs_clarification=True,
                        clarification_question=f"What would you like to buy? Available stock: {stock_names}.",
                    )
                inv_names = ", ".join(world.items[i].name for i in state.inventory) or "nothing"
                return ParserResponseModel(
                    needs_clarification=True,
                    clarification_question=f"What would you like to sell? You carry: {inv_names}.",
                )

            if item_raw in {"it", "that"}:
                ref = _last_referenced_entity(state, "item", world, prior_actions)
                if ref:
                    return TradeAction(npc=npc_id, operation=op, item=ref, quantity=1)

            pool = state.npc_stock.get(npc_id, []) if op == TradeOperation.BUY else state.inventory
            scoped = _find_matching_items(item_raw, world, pool)
            if len(scoped) == 1:
                return TradeAction(npc=npc_id, operation=op, item=scoped[0], quantity=1)
            all_matches = _find_matching_items(item_raw, world)
            if len(all_matches) == 1:
                return TradeAction(npc=npc_id, operation=op, item=all_matches[0], quantity=1)
            if len(all_matches) > 1:
                names = ", ".join(world.items[i].name for i in all_matches)
                return ParserResponseModel(
                    needs_clarification=True,
                    clarification_question=f"Which item did you mean: {names}?",
                )
            return TradeAction(npc=npc_id, operation=op, item=item_raw.replace(" ", "_"), quantity=1)

        # Fallback: unrecognized intent
        return ParserResponseModel(
            unsupported_intent=True,
            unsupported_reason="I didn't recognize a valid adventure action in that phrasing. Try move, take, drop, use, talk, buy/sell, look, or inventory.",
            actions=[],
        )


class MockNarrator:
    """Grounded deterministic narrator used in MOCK_LLM=1 and as live Stage 2 fallback."""

    def narrate(
        self,
        *,
        state: GameState,
        world: WorldDefinition,
        results: list[ActionExecutionResult],
        terminal_narration: str | None = None,
        already_terminal: bool = False,
        unsupported_reason: str | None = None,
    ) -> str:
        if already_terminal:
            if state.status == "won":
                return "The adventure has already concluded in triumph. Start a new game or load a save to journey again."
            return "Your journey has already ended. Start a new game or load a saved chapter to try again."

        if unsupported_reason:
            return f"Nothing comes of that attempt. {unsupported_reason}"

        if not results:
            room = world.rooms[state.room]
            return f"You stand in {room.name}. {room.description.strip()}"

        paragraphs: list[str] = []
        moved_to_room: str | None = None
        for res in results:
            paragraphs.append(res.message)
            if res.valid and res.type == ActionType.MOVE and "room" in res.state_changes:
                moved_to_room = res.state_changes["room"]["to"]

        if moved_to_room and state.status == "playing":
            dest = world.rooms[moved_to_room]
            exits = ", ".join(sorted(dest.exits.keys())) or "none"
            extras: list[str] = [dest.description.strip(), f"Exits lead {exits}."]
            room_items = [world.items[i].name for i in state.room_items.get(dest.id, [])]
            if room_items:
                extras.append(f"You notice: {', '.join(room_items)}.")
            room_npcs = [world.npcs[n].name for n in dest.npcs]
            if room_npcs:
                extras.append(f"Here: {', '.join(room_npcs)}.")
            paragraphs.append(" ".join(extras))

        if terminal_narration:
            paragraphs.append(terminal_narration.strip())

        return "\n\n".join(p for p in paragraphs if p)
