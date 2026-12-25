"""The agent loop, written out by hand.

One iteration = one model call plus the tools it asked for. The loop owns every rule the model
could break: step budget, input validation, repeated calls, malformed output and citations.
"""

import json
import time
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from opspilot.agent.citations import verify_report
from opspilot.agent.prompts import SUBMIT_NOW, SYSTEM_PROMPT, describe_alert, wrap_untrusted
from opspilot.agent.schemas import HypothesisUpdate, IncidentReport, VerifiedReport
from opspilot.agent.tools import Toolbox, ToolResult, format_validation_error
from opspilot.providers.base import (
    Message,
    ModelProvider,
    ModelResponse,
    ProviderError,
    ToolCall,
    ToolDefinition,
    ToolOutput,
    Usage,
    tool_schema,
)
from opspilot.simulator.models import IncidentView
from opspilot.simulator.topology import TOPOLOGY

EventType = Literal["step", "tool_call", "tool_result", "hypothesis", "warning", "report"]
Emit = Callable[[EventType, dict[str, Any]], None]
RunStatus = Literal["completed", "inconclusive", "failed", "cancelled"]

SUBMIT = "submit_report"
HYPOTHESIS = "update_hypothesis"
MAX_CALLS_PER_STEP = 6
MAX_MALFORMED = 3
MODEL_RETRIES = 2
MAX_SEND_BACKS = 2
# Final model calls that are reserved for writing and correcting the report.
RESERVED_STEPS = 2

SUBMIT_DEFINITION = ToolDefinition(
    name=SUBMIT,
    description="Finish the investigation with a structured report and one proposed fix.",
    parameters=tool_schema(IncidentReport),
)
_HYPOTHESIS_DEFINITION = ToolDefinition(
    name=HYPOTHESIS,
    description="Create a hypothesis or change its status, for the human following along.",
    parameters=tool_schema(HypothesisUpdate),
)


class AgentResult(BaseModel):
    status: RunStatus
    verified: VerifiedReport | None = None
    steps: int = 0
    tool_calls: int = 0
    malformed_outputs: int = 0
    usage: Usage = Field(default_factory=Usage)
    duration_s: float = 0.0
    error: str | None = None


def _definitions(toolbox: Toolbox) -> list[ToolDefinition]:
    definitions = []
    for spec in toolbox.specs:
        schema = tool_schema(spec.input_model)
        schema["properties"]["purpose"] = {
            "type": "string",
            "description": "One short sentence for the human: what are you checking?",
        }
        definitions.append(
            ToolDefinition(name=spec.name, description=spec.description, parameters=schema)
        )
    return [*definitions, _HYPOTHESIS_DEFINITION, SUBMIT_DEFINITION]


class InvestigationAgent:
    def __init__(
        self,
        provider: ModelProvider,
        toolbox: Toolbox,
        view: IncidentView,
        emit: Emit | None = None,
        max_steps: int = 14,
        should_stop: Callable[[], bool] | None = None,
        retry_wait_s: float = 1.0,
    ) -> None:
        self._provider = provider
        self._toolbox = toolbox
        self._view = view
        self._emit: Emit = emit or (lambda _type, _payload: None)
        self._max_steps = max_steps
        self._should_stop = should_stop or (lambda: False)
        self._retry_wait_s = retry_wait_s
        self._result = AgentResult(status="failed")
        self._completed_calls: set[str] = set()
        self._send_backs = 0
        self._hypotheses: dict[str, str] = {}

    def run(self) -> AgentResult:
        started = time.perf_counter()
        try:
            self._result.status = self._loop()
        except ProviderError as exc:
            self._result.status = "failed"
            self._result.error = str(exc)
        self._result.duration_s = round(time.perf_counter() - started, 2)
        return self._result

    def _loop(self) -> RunStatus:
        tools = _definitions(self._toolbox)
        messages = [Message(role="user", text=describe_alert(self._view.alert, self._view))]
        malformed_in_a_row = 0
        for step in range(1, self._max_steps + 1):
            if self._should_stop():
                return "cancelled"
            self._result.steps = step
            finishing = self._max_steps - step < RESERVED_STEPS
            if finishing:
                messages[-1].text = f"{messages[-1].text}\n\n{SUBMIT_NOW}".strip()
            self._emit("step", {"step": step, "max_steps": self._max_steps})
            response = self._ask_model(messages, tools, SUBMIT if finishing else None)
            messages.append(
                Message(
                    role="assistant",
                    text=response.text,
                    tool_calls=response.tool_calls,
                    native=response.native,
                )
            )
            if not response.tool_calls:
                malformed_in_a_row += 1
                self._result.malformed_outputs += 1
                self._warn(step, "The model answered without a valid tool call.")
                if malformed_in_a_row >= MAX_MALFORMED:
                    self._result.error = "The model repeatedly failed to call a tool."
                    return "failed"
                messages.append(
                    Message(role="user", text="Continue by calling exactly one of the tools.")
                )
                continue
            malformed_in_a_row = 0
            outputs = []
            for position, call in enumerate(response.tool_calls):
                if position >= MAX_CALLS_PER_STEP:
                    outputs.append(_error(call, "Too many calls in one step. Ask again later."))
                    continue
                output = self._handle(step, call)
                if output is None:
                    return "completed"
                outputs.append(output)
            messages.append(Message(role="user", tool_outputs=outputs))
        self._result.error = f"No valid report after {self._max_steps} steps."
        return "inconclusive"

    def _ask_model(
        self, messages: list[Message], tools: list[ToolDefinition], force_tool: str | None
    ) -> ModelResponse:
        for attempt in range(MODEL_RETRIES + 1):
            try:
                response = self._provider.complete(SYSTEM_PROMPT, messages, tools, force_tool)
                self._result.usage.add(response.usage)
                return response
            except ProviderError as exc:
                if not exc.retryable or attempt == MODEL_RETRIES or self._should_stop():
                    raise
                self._warn(self._result.steps, f"{exc} Retrying.")
                time.sleep(self._retry_wait_s * 2**attempt)
        raise AssertionError("unreachable")

    def _handle(self, step: int, call: ToolCall) -> ToolOutput | None:
        """Run one call. Returns None once a report has been accepted."""
        if call.name == SUBMIT:
            return self._submit(step, call)
        if call.name == HYPOTHESIS:
            return self._hypothesis(step, call)
        return self._investigate(step, call)

    def _investigate(self, step: int, call: ToolCall) -> ToolOutput:
        arguments = {k: v for k, v in call.arguments.items() if k != "purpose" and v is not None}
        purpose = str(call.arguments.get("purpose") or "")[:200]
        self._result.tool_calls += 1
        self._emit(
            "tool_call",
            {
                "step": step,
                "call_id": call.id,
                "tool": call.name,
                "arguments": arguments,
                "purpose": purpose,
            },
        )
        fingerprint = json.dumps([call.name, arguments], sort_keys=True, default=str)
        started = time.perf_counter()
        if fingerprint in self._completed_calls:
            message = (
                "You already made this exact call. Use the earlier result or try another step."
            )
            result = ToolResult(False, "Repeated call skipped", {"error": message})
        else:
            result = self._toolbox.run(call.name, arguments)
            if result.ok:
                self._completed_calls.add(fingerprint)
        self._emit(
            "tool_result",
            {
                "step": step,
                "call_id": call.id,
                "tool": call.name,
                "ok": result.ok,
                "summary": result.summary,
                "data": result.data,
                "citable_ids": sorted(result.ids),
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            },
        )
        if result.withheld:
            self._warn(
                step, "Possible prompt injection found in tool output. The text was withheld."
            )
        content = json.dumps(result.data, ensure_ascii=False)
        return ToolOutput(
            call_id=call.id,
            name=call.name,
            content=wrap_untrusted(content) if result.ok else content,
            is_error=not result.ok,
            data=result.data,
        )

    def _hypothesis(self, step: int, call: ToolCall) -> ToolOutput:
        try:
            update = HypothesisUpdate.model_validate(call.arguments)
        except ValidationError as exc:
            return _error(call, f"Invalid hypothesis: {format_validation_error(exc)}")
        statement = update.statement or self._hypotheses.get(update.hypothesis_id, "")
        if not statement:
            return _error(call, f"{update.hypothesis_id} is new, so it needs a statement.")
        self._hypotheses[update.hypothesis_id] = statement
        self._emit("hypothesis", {"step": step, **update.model_dump(), "statement": statement})
        return ToolOutput(call_id=call.id, name=call.name, content="Recorded.")

    def _submit(self, step: int, call: ToolCall) -> ToolOutput | None:
        try:
            report = IncidentReport.model_validate(call.arguments)
        except ValidationError as exc:
            problem = format_validation_error(exc)
            self._result.malformed_outputs += 1
            self._warn(step, f"Report rejected: {problem}")
            return _error(call, f"The report is not valid. Fix and submit again: {problem}")
        for rejected in report.rejected_hypotheses:  # readers do not know what "H2" means
            rejected.hypothesis = self._hypotheses.get(rejected.hypothesis, rejected.hypothesis)
        verified = verify_report(
            report, self._view, self._toolbox.seen_ids, self._toolbox.seen_runbooks
        )
        problems = [f"{c.citation_id}: {c.reason}." for c in verified.citations if not c.valid]
        if verified.fix_problem:
            problems.append(verified.fix_problem)
        if step <= self._max_steps - RESERVED_STEPS:  # tools are still available
            problems += investigation_gaps(report, self._toolbox)
        if problems and self._send_backs < MAX_SEND_BACKS and step < self._max_steps:
            self._send_backs += 1  # after the last chance, problems stay flagged in the report
            self._warn(step, f"Report sent back: {' '.join(problems)}")
            return _error(
                call,
                "The report was not accepted yet. Resolve these points, change your conclusion if "
                f"the new evidence contradicts it, then submit again: {' '.join(problems)}",
            )
        self._result.verified = verified
        self._emit("report", {"step": step, **verified.model_dump(mode="json")})
        return None

    def _warn(self, step: int, message: str) -> None:
        self._emit("warning", {"step": step, "message": message})


def investigation_gaps(report: IncidentReport, toolbox: Toolbox) -> list[str]:
    """Minimum standard for an investigation, independent of whether the answer is right."""
    gaps = []
    service = report.affected_service
    needed = {service, *TOPOLOGY[service].depends_on}
    if unexamined := sorted(needed - toolbox.examined_services):
        gaps.append(
            f"You did not check logs or metrics of {', '.join(unexamined)}. The fault may start "
            "there."
        )
    deployment_id = report.proposed_fix.deployment_id
    if deployment_id and deployment_id not in toolbox.read_diffs:
        gaps.append(f"Read the diff of {deployment_id} before blaming it.")
    if len(report.evidence) < 2:
        gaps.append("Cite at least two pieces of evidence.")
    if not report.rejected_hypotheses:
        gaps.append("Name at least one alternative explanation you ruled out, and why.")
    return gaps


def _error(call: ToolCall, message: str) -> ToolOutput:
    return ToolOutput(call_id=call.id, name=call.name, content=message, is_error=True)
