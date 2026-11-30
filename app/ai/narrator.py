"""Stage 2 Story Narrator grounded strictly in deterministic engine outcomes."""

from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any

from app.ai.client import LocalLLMClient
from app.ai.mock import MockNarrator
from app.ai.prompts import build_narrator_messages
from app.config import Settings
from app.domain.actions import ActionExecutionResult
from app.domain.exceptions import ModelOutputError, ModelUnavailableError
from app.domain.models import WorldDefinition
from app.domain.state import GameState


@dataclass
class NarrationOutcome:
    """Generated prose and telemetry from Stage 2 narration."""

    text: str
    latency_ms: float
    mode: str
    model: str
    used_fallback: bool = False
    request_meta: dict[str, Any] = field(default_factory=dict)
    raw_response: str = ""
    error_detail: str | None = None


def _violates_grounding(
    prose: str,
    after_state: GameState,
    results: list[ActionExecutionResult],
) -> str | None:
    """Detect blatant factual contradictions in live LLM narration."""
    low = prose.lower()
    if after_state.status != "won" and any(
        phrase in low for phrase in ("you have won", "victory is yours", "you won the game", "beacon shines once more")
    ):
        return "premature_victory_claim"
    if after_state.status != "lost" and any(
        phrase in low for phrase in ("you have died", "you collapse dead", "game over")
    ):
        return "false_death_claim"
    if any(not r.valid for r in results) and len(results) == 1:
        if results[0].type.value == "move" and "you arrive" in low:
            return "contradicts_failed_move"
        if results[0].type.value == "trade" and "you purchase" in low and "cannot" not in low and "not" not in low:
            return "contradicts_failed_trade"
    return None


class StoryNarrator:
    """Produces immersive prose grounded in validated engine outcomes."""

    def __init__(self, settings: Settings, client: LocalLLMClient | None = None) -> None:
        self._settings = settings
        self._client = client or LocalLLMClient(settings)
        self._fallback = MockNarrator()

    def narrate(
        self,
        *,
        player_input: str,
        before_state: GameState,
        after_state: GameState,
        world: WorldDefinition,
        results: list[ActionExecutionResult],
        terminal_narration: str | None = None,
        already_terminal: bool = False,
        unsupported_reason: str | None = None,
    ) -> NarrationOutcome:
        """Render grounded narration, falling back to deterministic prose on Stage 2 errors."""
        started = time.perf_counter()
        deterministic_text = self._fallback.narrate(
            state=after_state,
            world=world,
            results=results,
            terminal_narration=terminal_narration,
            already_terminal=already_terminal,
            unsupported_reason=unsupported_reason,
        )

        if self._settings.mock_llm or already_terminal:
            elapsed = round((time.perf_counter() - started) * 1000.0, 2)
            return NarrationOutcome(
                text=deterministic_text,
                latency_ms=elapsed,
                mode="mock" if self._settings.mock_llm else "deterministic-terminal",
                model="mock-grounded-narrator",
                used_fallback=False,
                raw_response=deterministic_text,
            )

        messages = build_narrator_messages(
            player_input=player_input,
            before_state=before_state,
            after_state=after_state,
            world=world,
            results=results,
            terminal_narration=terminal_narration,
            unsupported_reason=unsupported_reason,
            disable_thinking=self._settings.llm_disable_thinking,
        )

        try:
            llm_res = self._client.chat_completion(
                messages=messages,
                json_mode=False,
                max_tokens=160,
            )
            prose = llm_res.content.strip()
            if not prose:
                raise ModelOutputError("Narrator returned empty prose.")
            contradiction = _violates_grounding(prose, after_state, results)
            if contradiction:
                raise ModelOutputError(f"Narrator output failed grounding check: {contradiction}")
            elapsed = round((time.perf_counter() - started) * 1000.0, 2)
            return NarrationOutcome(
                text=prose,
                latency_ms=elapsed,
                mode="llm",
                model=llm_res.model,
                used_fallback=False,
                request_meta={
                    "endpoint": llm_res.endpoint,
                    "prompt_chars": llm_res.prompt_chars,
                    "usage": llm_res.usage,
                },
                raw_response=llm_res.raw_content,
            )
        except (ModelUnavailableError, ModelOutputError) as exc:
            elapsed = round((time.perf_counter() - started) * 1000.0, 2)
            return NarrationOutcome(
                text=deterministic_text,
                latency_ms=elapsed,
                mode="deterministic-fallback",
                model=self._settings.llm_model,
                used_fallback=True,
                error_detail=str(exc),
                raw_response=deterministic_text,
            )
