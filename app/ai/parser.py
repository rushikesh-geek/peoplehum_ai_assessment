"""Stage 1 Intent Parser orchestrating mock mode or local OpenAI-compatible LLM."""

from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any

from app.ai.client import LocalLLMClient
from app.ai.mock import MockParser
from app.ai.output_validator import ParserResponseModel, validate_parser_output
from app.ai.prompts import build_parser_messages
from app.config import Settings
from app.domain.exceptions import ModelOutputError
from app.domain.models import WorldDefinition
from app.domain.state import GameState


@dataclass
class ParseOutcome:
    """Result and full debug telemetry from Stage 1 intent parsing."""

    response: ParserResponseModel
    latency_ms: float
    mode: str
    model: str
    request_meta: dict[str, Any] = field(default_factory=dict)
    raw_response: str = ""
    thinking_text: str | None = None
    schema_valid: bool = True
    error_detail: str | None = None


class IntentParser:
    """Two-mode intent parser returning strict validated ParserResponseModel."""

    def __init__(self, settings: Settings, client: LocalLLMClient | None = None) -> None:
        self._settings = settings
        self._client = client or LocalLLMClient(settings)
        self._mock = MockParser()

    def parse(
        self,
        player_input: str,
        state: GameState,
        world: WorldDefinition,
    ) -> ParseOutcome:
        """Parse player input into validated structured actions or clarification."""
        started = time.perf_counter()

        if self._settings.mock_llm:
            parsed = self._mock.parse(
                player_input,
                state,
                world,
                max_actions=self._settings.max_actions_per_turn,
            )
            elapsed = round((time.perf_counter() - started) * 1000.0, 2)
            return ParseOutcome(
                response=parsed,
                latency_ms=elapsed,
                mode="mock",
                model="mock-deterministic-parser",
                request_meta={
                    "mock_llm": True,
                    "history_turns": min(len(state.recent_turns), self._settings.history_window_turns),
                    "input_chars": len(player_input),
                },
                raw_response=parsed.model_dump_json(),
                schema_valid=True,
            )

        messages = build_parser_messages(
            player_input,
            state,
            world,
            disable_thinking=self._settings.llm_disable_thinking,
            history_window=self._settings.history_window_turns,
            max_actions=self._settings.max_actions_per_turn,
        )

        attempts = 1 + max(0, self._settings.llm_max_retries)
        last_error: ModelOutputError | None = None
        last_raw = ""
        last_thinking: str | None = None
        last_model = self._settings.llm_model
        last_meta: dict[str, Any] = {}

        for attempt in range(attempts):
            call_messages = list(messages)
            if attempt > 0 and last_error is not None:
                call_messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Your previous JSON failed schema validation ({last_error}). "
                            "Return ONLY valid JSON matching the exact schema with no extra fields."
                        ),
                    }
                )

            llm_res = self._client.chat_completion(
                messages=call_messages,
                json_mode=True,
                max_tokens=220,
            )
            last_raw = llm_res.raw_content
            last_thinking = llm_res.thinking_text
            last_model = llm_res.model
            last_meta = {
                "endpoint": llm_res.endpoint,
                "model": llm_res.model,
                "attempt": attempt + 1,
                "prompt_chars": llm_res.prompt_chars,
                "usage": llm_res.usage,
                "thinking_stripped": llm_res.thinking_text is not None,
            }

            try:
                parsed = validate_parser_output(
                    llm_res.content,
                    world,
                    max_actions=self._settings.max_actions_per_turn,
                )
                elapsed = round((time.perf_counter() - started) * 1000.0, 2)
                return ParseOutcome(
                    response=parsed,
                    latency_ms=elapsed,
                    mode="llm",
                    model=last_model,
                    request_meta=last_meta,
                    raw_response=last_raw,
                    thinking_text=last_thinking,
                    schema_valid=True,
                )
            except ModelOutputError as exc:
                last_error = exc

        raise ModelOutputError(
            f"Parser output remained invalid after {attempts} attempt(s): {last_error}"
        )
