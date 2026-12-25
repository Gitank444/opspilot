"""Local models through Ollama's /api/chat (https://docs.ollama.com/api/chat)."""

import json
import uuid
from typing import Any

import httpx

from opspilot.providers.base import (
    Message,
    ModelResponse,
    ProviderError,
    ToolCall,
    ToolDefinition,
    Usage,
    recover_tool_calls,
)

# Stops a small model that never ends its answer.
MAX_OUTPUT_TOKENS = 3000


class OllamaProvider:
    name = "ollama"
    is_live = True

    def __init__(
        self,
        url: str,
        model: str,
        num_ctx: int = 12288,
        timeout_s: float = 240.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.model = model
        self._num_ctx = num_ctx
        self._client = httpx.Client(
            base_url=url.rstrip("/"), timeout=timeout_s, transport=transport
        )

    def complete(
        self,
        system: str,
        messages: list[Message],
        tools: list[ToolDefinition],
        force_tool: str | None = None,
    ) -> ModelResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, *_to_wire(messages)],
            "stream": False,
            "options": {
                "num_ctx": self._num_ctx,
                "num_predict": MAX_OUTPUT_TOKENS,
                "temperature": 0,
                "seed": 7,
            },
            "keep_alive": "10m",
        }
        forced = next((t for t in tools if t.name == force_tool), None)
        if forced:
            # Constrained decoding: the reply is guaranteed to follow the tool's schema.
            payload["format"] = forced.parameters
        else:
            payload["tools"] = [
                {"type": "function", "function": tool.model_dump()} for tool in tools
            ]
        body = self._post(payload)
        message = body.get("message") or {}
        text = str(message.get("content") or "")
        usage = Usage(
            input_tokens=int(body.get("prompt_eval_count") or 0),
            output_tokens=int(body.get("eval_count") or 0),
        )
        calls = _native_calls(message.get("tool_calls"))
        if forced and not calls:
            try:
                arguments = json.loads(text, strict=False)
            except json.JSONDecodeError:
                arguments = None  # cut off; the loop treats this as malformed output
            if isinstance(arguments, dict):
                calls = [ToolCall(id=_new_id(), name=forced.name, arguments=arguments)]
        if not calls:
            calls = [
                call.model_copy(update={"id": _new_id()})
                for call in recover_tool_calls(text, tools)
            ]
        return ModelResponse(text="" if calls else text, tool_calls=calls, usage=usage)

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            response = self._client.post("/api/chat", json=payload)
            response.raise_for_status()
            body: dict[str, Any] = response.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 404:
                raise ProviderError(
                    f"Ollama does not have the model '{self.model}'. Run: ollama pull {self.model}"
                ) from exc
            raise ProviderError(
                f"Ollama returned HTTP {status}: {exc.response.text[:200]}", status >= 500
            ) from exc
        except httpx.TimeoutException as exc:
            raise ProviderError("Ollama did not answer in time.", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                "Cannot reach Ollama. Start it with: ollama serve", retryable=True
            ) from exc
        except ValueError as exc:
            raise ProviderError("Ollama returned invalid JSON.", retryable=True) from exc
        return body


def _new_id() -> str:
    return f"call_{uuid.uuid4().hex[:8]}"


def _native_calls(raw: Any) -> list[ToolCall]:
    calls = []
    for item in raw or []:
        function = item.get("function", {})
        arguments = function.get("arguments", {})
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                arguments = {"_invalid_json": arguments[:200]}
        if isinstance(arguments, dict):
            calls.append(
                ToolCall(id=_new_id(), name=str(function.get("name", "")), arguments=arguments)
            )
    return calls


def _to_wire(messages: list[Message]) -> list[dict[str, Any]]:
    wire: list[dict[str, Any]] = []
    for message in messages:
        for output in message.tool_outputs:
            wire.append({"role": "tool", "tool_name": output.name, "content": output.content})
        if message.tool_calls:
            wire.append(
                {
                    "role": "assistant",
                    "content": message.text,
                    "tool_calls": [
                        {"function": {"name": c.name, "arguments": c.arguments}}
                        for c in message.tool_calls
                    ],
                }
            )
        elif message.text:
            wire.append({"role": message.role, "content": message.text})
    return wire
