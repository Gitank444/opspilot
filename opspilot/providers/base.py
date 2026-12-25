"""The provider interface: one method, provider-neutral messages."""

import json
from collections.abc import Iterator
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field


class ProviderError(Exception):
    """The model could not produce a response."""

    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


class ToolDefinition(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: dict[str, Any]


class ToolOutput(BaseModel):
    call_id: str
    name: str
    content: str
    is_error: bool = False
    data: dict[str, Any] = Field(default_factory=dict)  # parsed form, used by replay only


class Message(BaseModel):
    role: Literal["user", "assistant"]
    text: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_outputs: list[ToolOutput] = Field(default_factory=list)
    # Provider-specific content that has to be sent back unchanged (thinking blocks, for example).
    native: Any = None


class Usage(BaseModel):
    input_tokens: int = 0  # includes cached tokens
    output_tokens: int = 0
    cost_usd: float | None = None

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        if other.cost_usd is not None:
            self.cost_usd = (self.cost_usd or 0.0) + other.cost_usd


class ModelResponse(BaseModel):
    text: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    native: Any = None


class ModelProvider(Protocol):
    name: str
    model: str
    is_live: bool  # False for replay; the evaluator refuses providers that are not live

    def complete(
        self,
        system: str,
        messages: list[Message],
        tools: list[ToolDefinition],
        force_tool: str | None = None,
    ) -> ModelResponse:
        """Return the next assistant turn. `force_tool` asks for a call to that tool."""
        ...


_DROPPED_KEYS = frozenset({"title", "maxLength", "minLength", "default"})


def tool_schema(model: type[BaseModel]) -> dict[str, Any]:
    """JSON schema with references inlined and only widely supported keywords kept.

    Dropped limits are still enforced, because every tool input is validated with Pydantic.
    """
    schema = model.model_json_schema()
    definitions = schema.pop("$defs", {})

    def clean(node: Any) -> Any:
        if isinstance(node, list):
            return [clean(item) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            target = definitions[node["$ref"].rsplit("/", 1)[-1]]
            return clean({**target, **{k: v for k, v in node.items() if k != "$ref"}})
        cleaned: dict[str, Any] = {}
        for key, value in node.items():
            if key == "properties":  # keys here are field names, not keywords
                cleaned[key] = {name: clean(sub) for name, sub in value.items()}
            elif key not in _DROPPED_KEYS:
                cleaned[key] = clean(value)
        return cleaned

    result: dict[str, Any] = clean(schema)
    return result


def _json_objects(text: str) -> Iterator[dict[str, Any]]:
    decoder = json.JSONDecoder(strict=False)
    position = text.find("{")
    while position != -1:
        try:
            value, end = decoder.raw_decode(text, position)
        except json.JSONDecodeError:
            end = position + 1
        else:
            if isinstance(value, dict):
                yield value
        position = text.find("{", end)


def recover_tool_calls(text: str, tools: list[ToolDefinition]) -> list[ToolCall]:
    """Find tool calls that a small model wrote as plain JSON text.

    Arguments without a tool name are accepted if they contain every required field of a tool
    with at least three required fields, which makes the match unambiguous.
    """
    known_tools = {t.name for t in tools}
    signatures = {
        t.name: set(t.parameters["required"])
        for t in tools
        if len(t.parameters.get("required", [])) >= 3
    }
    calls: list[ToolCall] = []
    for candidate in _json_objects(text):
        name = candidate.get("name")
        arguments = candidate.get("arguments", candidate.get("parameters"))
        if name is None and arguments is None:
            name = next((n for n, keys in signatures.items() if keys <= set(candidate)), None)
            arguments = candidate
        if name in known_tools and isinstance(arguments, dict):
            calls.append(ToolCall(id=f"text_{len(calls)}", name=name, arguments=arguments))
    return calls
