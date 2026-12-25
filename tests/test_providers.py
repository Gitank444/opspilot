import json
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx
import httpx2
import pytest

from opspilot.agent.loop import SUBMIT_DEFINITION
from opspilot.agent.schemas import IncidentReport
from opspilot.config import Settings
from opspilot.providers.anthropic_provider import AnthropicProvider, estimate_cost
from opspilot.providers.base import (
    Message,
    ProviderError,
    ToolCall,
    ToolDefinition,
    ToolOutput,
    recover_tool_calls,
    tool_schema,
)
from opspilot.providers.factory import build_live_provider, provider_status
from opspilot.providers.ollama import OllamaProvider

TOOL = ToolDefinition(name="get_diff", description="d", parameters={"type": "object"})
HISTORY = [
    Message(role="user", text="alert"),
    Message(
        role="assistant",
        tool_calls=[ToolCall(id="c1", name="get_diff", arguments={"deployment_id": "DEP-1234"})],
        native=[{"type": "thinking", "thinking": "", "signature": "s"}],
    ),
    Message(
        role="user",
        text="hurry",
        tool_outputs=[ToolOutput(call_id="c1", name="get_diff", content="x", is_error=True)],
    ),
]


def ollama(handler: Any) -> OllamaProvider:
    return OllamaProvider("http://test", "m", transport=httpx.MockTransport(handler))


def reply(**message: Any) -> httpx.Response:
    body = {"message": message, "prompt_eval_count": 12, "eval_count": 3}
    return httpx.Response(200, json=body)


def test_schema_has_no_references_and_keeps_field_names() -> None:
    schema = tool_schema(IncidentReport)
    text = json.dumps(schema)
    assert "$ref" not in text
    assert "maxLength" not in text
    fix = schema["properties"]["proposed_fix"]
    assert "rollback_deployment" in fix["properties"]["action"]["enum"]


def test_ollama_sends_history_and_reads_tool_calls() -> None:
    sent: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return reply(
            content="", tool_calls=[{"function": {"name": "get_diff", "arguments": {"a": 1}}}]
        )

    response = ollama(handler).complete("sys", HISTORY, [TOOL])
    assert response.tool_calls[0].arguments == {"a": 1}
    assert response.usage.input_tokens == 12
    assert [m["role"] for m in sent["messages"]] == ["system", "user", "assistant", "tool", "user"]
    assert sent["messages"][3]["tool_name"] == "get_diff"
    assert sent["tools"][0]["function"]["name"] == "get_diff"


def test_ollama_forces_a_tool_with_constrained_output() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["format"] == SUBMIT_DEFINITION.parameters
        assert "tools" not in body
        return reply(content='{"confidence": 1}')

    response = ollama(handler).complete("s", HISTORY[:1], [SUBMIT_DEFINITION], "submit_report")
    assert response.tool_calls[0].name == "submit_report"
    assert response.tool_calls[0].arguments == {"confidence": 1}


def test_ollama_cut_off_json_is_not_a_tool_call() -> None:
    provider = ollama(lambda _: reply(content='{"confidence": '))
    assert not provider.complete("s", HISTORY[:1], [SUBMIT_DEFINITION], "submit_report").tool_calls


@pytest.mark.parametrize(
    ("status", "message", "retryable"),
    [(404, "ollama pull m", False), (500, "HTTP 500", True), (400, "HTTP 400", False)],
)
def test_ollama_errors_are_helpful(status: int, message: str, retryable: bool) -> None:
    provider = ollama(lambda _: httpx.Response(status, text="oops"))
    with pytest.raises(ProviderError, match=message) as error:
        provider.complete("s", HISTORY[:1], [TOOL])
    assert error.value.retryable is retryable


def test_ollama_not_running() -> None:
    def refuse(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(ProviderError, match="ollama serve"):
        ollama(refuse).complete("s", HISTORY[:1], [TOOL])


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ('```json\n{"name": "get_diff", "arguments": {"x": 1}}\n```', 1),
        ('{"name": "get_diff", "parameters": {}} {"name": "get_diff", "arguments": {}}', 2),
        ('{"name": "rm", "arguments": {}}', 0),
        ('{"name": "get_diff", "arguments": "x"}', 0),
        ("{broken", 0),
        ("no json", 0),
    ],
)
def test_tool_calls_written_as_text_are_recovered(text: str, count: int) -> None:
    assert len(recover_tool_calls(text, [TOOL])) == count


def test_bare_report_is_recognised_as_submission() -> None:
    report = {k: "x" for k in SUBMIT_DEFINITION.parameters["required"]}
    [call] = recover_tool_calls(f"Here it is: {json.dumps(report)}", [TOOL, SUBMIT_DEFINITION])
    assert call.name == "submit_report"
    assert call.arguments == report
    del report["root_cause"]
    assert not recover_tool_calls(json.dumps(report), [TOOL, SUBMIT_DEFINITION])


class FakeAnthropic:
    def __init__(self, outcome: Any) -> None:
        self.request: dict[str, Any] = {}
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self._outcome = outcome

    def _create(self, **request: Any) -> Any:
        self.request = request
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome


def claude_reply(stop_reason: str = "tool_use") -> SimpleNamespace:
    return SimpleNamespace(
        model="claude-opus-5-6",
        stop_reason=stop_reason,
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="tool_use", id="t1", name="get_diff", input={"a": 1}),
        ],
        usage=SimpleNamespace(
            input_tokens=1000,
            output_tokens=100,
            cache_creation_input_tokens=None,
            cache_read_input_tokens=2000,
        ),
    )


def claude(outcome: Any, model: str = "claude-opus-5-6") -> tuple[AnthropicProvider, FakeAnthropic]:
    fake = FakeAnthropic(outcome)
    return AnthropicProvider("key", model, client=fake), fake


def test_claude_request_and_response() -> None:
    provider, fake = claude(claude_reply())
    response = provider.complete("sys", HISTORY, [TOOL], force_tool="get_diff")
    assert response.tool_calls[0].id == "t1"
    assert response.native[0].type == "thinking"
    assert response.usage.input_tokens == 3000
    assert response.usage.cost_usd == pytest.approx((1000 * 4 + 2000 * 0.2 + 100 * 20) / 1e6)
    # Current models reject forced tool use and need thinking blocks back unchanged.
    assert "tool_choice" not in fake.request
    assert fake.request["messages"][1]["content"] == HISTORY[1].native
    result, text = fake.request["messages"][2]["content"]
    assert result["tool_use_id"] == "c1"
    assert result["is_error"]
    assert text["text"] == "hurry"
    assert fake.request["fallbacks"] == "default"


def test_claude_haiku_has_no_fallback_parameter() -> None:
    provider, fake = claude(claude_reply(), "claude-haiku-5-5")
    provider.complete("s", HISTORY[:1], [TOOL])
    assert "fallbacks" not in fake.request


@pytest.mark.parametrize(
    ("reason", "retryable"), [("max_tokens", True), ("refusal", False), ("anything_new", True)]
)
def test_claude_early_stops_never_run_tools(reason: str, retryable: bool) -> None:
    provider, _ = claude(claude_reply(reason))
    with pytest.raises(ProviderError) as error:
        provider.complete("s", HISTORY[:1], [TOOL])
    assert error.value.retryable is retryable


def test_claude_errors_do_not_contain_the_key() -> None:
    response = httpx2.Response(401, request=httpx2.Request("POST", "http://test"))
    error = anthropic.AuthenticationError("bad key", response=response, body=None)
    provider, _ = claude(error)
    with pytest.raises(ProviderError, match=r"Check \.env") as raised:
        provider.complete("s", HISTORY[:1], [TOOL])
    assert "key'" not in str(raised.value)


def test_unknown_model_has_no_invented_price() -> None:
    assert estimate_cost("claude-future", 1, 1, 1, 1) is None


def test_missing_key_is_reported(settings: Settings) -> None:
    assert not provider_status(settings, "anthropic").ready
    with pytest.raises(ProviderError, match="ANTHROPIC_API_KEY"):
        build_live_provider(settings, "anthropic")
    with pytest.raises(ProviderError, match="not a live provider"):
        build_live_provider(settings, "replay")


def test_key_is_never_printed(settings: Settings) -> None:
    secret = Settings(anthropic_api_key="sk-secret", data_dir=settings.data_dir)  # type: ignore[arg-type]
    assert secret.has_anthropic_key
    assert "sk-secret" not in repr(secret)
