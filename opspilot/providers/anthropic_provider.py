"""Claude through the official Anthropic SDK (https://platform.claude.com/docs)."""

from typing import Any, NamedTuple

import anthropic

from opspilot.providers.base import (
    Message,
    ModelResponse,
    ProviderError,
    ToolCall,
    ToolDefinition,
    Usage,
)


class Price(NamedTuple):
    """USD per million tokens."""

    input: float
    output: float
    cache_read: float


# Source: https://platform.claude.com/docs/en/about-claude/pricing (checked 2026-12-25).
# Unknown models report no cost instead of a guess.
PRICES: dict[str, Price] = {
    "claude-fable-5-2": Price(8.00, 40.00, 0.20),
    "claude-opus-5-6": Price(4.00, 20.00, 0.20),
    "claude-opus-5-5": Price(4.00, 20.00, 0.20),
    "claude-sonnet-5-6": Price(2.00, 10.00, 0.10),
    "claude-sonnet-5-5": Price(2.00, 10.00, 0.10),
    "claude-haiku-5-5": Price(0.10, 0.50, 0.01),
}
_CACHE_WRITE_FACTOR = 1.25
_FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models for which the API can re-run a declined request on another model.
_FALLBACK_MODELS = frozenset(PRICES) - {"claude-haiku-5-5"}


def estimate_cost(
    model: str, uncached: int, cache_write: int, cache_read: int, output: int
) -> float | None:
    price = PRICES.get(model)
    if price is None:
        return None
    if model == "claude-haiku-5-5" and uncached + cache_write + cache_read > 100_000:
        price = Price(0.50, 2.50, 0.05)  # long-prompt rate
    return (
        uncached * price.input
        + cache_write * price.input * _CACHE_WRITE_FACTOR
        + cache_read * price.cache_read
        + output * price.output
    ) / 1_000_000


class AnthropicProvider:
    name = "anthropic"
    is_live = True

    def __init__(
        self,
        api_key: str,
        model: str,
        effort: str = "medium",
        timeout_s: float = 240.0,
        client: Any = None,
    ) -> None:
        self.model = model
        self._effort = effort
        # The SDK retries rate limits, overload and connection errors itself.
        self._client = client or anthropic.Anthropic(api_key=api_key, timeout=timeout_s)

    def complete(
        self,
        system: str,
        messages: list[Message],
        tools: list[ToolDefinition],
        force_tool: str | None = None,
    ) -> ModelResponse:
        # Current models reject a forced tool_choice, so `force_tool` relies on the instruction
        # that the agent loop adds to the last message.
        request: dict[str, Any] = {
            "model": self.model,
            "max_tokens": 16000,
            "system": system,
            "messages": _to_wire(messages),
            "tools": [
                {"name": t.name, "description": t.description, "input_schema": t.parameters}
                for t in tools
            ],
            "output_config": {"effort": self._effort},
            "cache_control": {"type": "ephemeral"},
        }
        if self.model in _FALLBACK_MODELS:
            request |= {"betas": [_FALLBACK_BETA], "fallbacks": "default"}
        try:
            response = self._client.beta.messages.create(**request)
        except anthropic.AuthenticationError as exc:
            raise ProviderError("Anthropic rejected the API key. Check .env.") from exc
        except anthropic.NotFoundError as exc:
            raise ProviderError(f"Anthropic does not know the model '{self.model}'.") from exc
        except anthropic.RateLimitError as exc:
            raise ProviderError("Anthropic rate limit reached. Try again later.") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"Anthropic error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError("Cannot reach the Anthropic API.") from exc
        return self._parse(response)

    def _parse(self, response: Any) -> ModelResponse:
        calls = [
            ToolCall(id=b.id, name=b.name, arguments=dict(b.input))
            for b in response.content
            if b.type == "tool_use"
        ]
        if response.stop_reason == "refusal":
            raise ProviderError("The model declined to answer this request.")
        if response.stop_reason not in ("tool_use", "end_turn"):
            # max_tokens and similar stops can leave incomplete calls that must not run.
            raise ProviderError(f"The model stopped early: {response.stop_reason}", retryable=True)
        usage = response.usage
        cache_write = usage.cache_creation_input_tokens or 0
        cache_read = usage.cache_read_input_tokens or 0
        return ModelResponse(
            text="".join(b.text for b in response.content if b.type == "text"),
            tool_calls=calls,
            usage=Usage(
                input_tokens=usage.input_tokens + cache_write + cache_read,
                output_tokens=usage.output_tokens,
                cost_usd=estimate_cost(
                    response.model, usage.input_tokens, cache_write, cache_read, usage.output_tokens
                ),
            ),
            native=response.content,
        )


def _to_wire(messages: list[Message]) -> list[dict[str, Any]]:
    wire: list[dict[str, Any]] = []
    for message in messages:
        if message.role == "assistant":
            # Echo the original blocks: thinking must be returned unchanged.
            wire.append({"role": "assistant", "content": message.native or message.text})
            continue
        content: list[dict[str, Any]] = [
            {
                "type": "tool_result",
                "tool_use_id": output.call_id,
                "content": output.content,
                "is_error": output.is_error,
            }
            for output in message.tool_outputs
        ]
        if message.text:
            content.append({"type": "text", "text": message.text})
        wire.append({"role": "user", "content": content})
    return wire
