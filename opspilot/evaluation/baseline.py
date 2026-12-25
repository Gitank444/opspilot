"""Single-prompt baseline: one model call with a fixed data dump and no tools.

Like the agent, it may repair a badly formatted report once, so the comparison measures diagnosis
and not JSON formatting. The repair message says nothing about the diagnosis.

It uses the same model, report schema, category guide and citation check as the agent. It sees
the alert, dependencies, the 25 most severe log groups, all metric summaries and the deployment
list. Like a first glance at a dashboard, it does not include diffs or runbooks.
"""

import json
import time

from pydantic import ValidationError

from opspilot.agent.citations import verify_report
from opspilot.agent.loop import SUBMIT, SUBMIT_DEFINITION, AgentResult
from opspilot.agent.prompts import BASELINE_PROMPT, SUBMIT_NOW, describe_alert, wrap_untrusted
from opspilot.agent.schemas import IncidentReport
from opspilot.agent.tools import Toolbox, format_validation_error
from opspilot.providers.base import Message, ModelProvider, ProviderError, ToolOutput
from opspilot.simulator.models import SERVICES, IncidentView

MAX_ATTEMPTS = 2


def build_snapshot(toolbox: Toolbox) -> str:
    metrics = [toolbox.run("query_metrics", {"service": s}).data for s in SERVICES]
    logs = [
        toolbox.run("search_logs", {"level": level, "limit": limit}).data["groups"]
        for level, limit in (("ERROR", 15), ("WARN", 10))
    ]
    return json.dumps(
        {
            "dependencies": toolbox.run("get_dependencies", {}).data["services"],
            "logs": [*logs[0], *logs[1]],
            "metrics": metrics,
            "deployments": toolbox.run("list_deployments", {}).data["deployments"],
        },
        ensure_ascii=False,
    )


def run_baseline(provider: ModelProvider, toolbox: Toolbox, view: IncidentView) -> AgentResult:
    started = time.perf_counter()
    result = AgentResult(status="failed")
    prompt = (
        f"{describe_alert(view.alert, view)}\n\n{wrap_untrusted(build_snapshot(toolbox))}\n\n"
        f"{SUBMIT_NOW}"
    )
    messages = [Message(role="user", text=prompt)]
    try:
        for _ in range(MAX_ATTEMPTS):
            result.steps += 1
            response = provider.complete(BASELINE_PROMPT, messages, [SUBMIT_DEFINITION], SUBMIT)
            result.usage.add(response.usage)
            call = next((c for c in response.tool_calls if c.name == SUBMIT), None)
            if call is None:
                result.error = "The model did not return a report."
                break
            try:
                report = IncidentReport.model_validate(call.arguments)
            except ValidationError as exc:
                result.malformed_outputs += 1
                result.error = f"Invalid report: {format_validation_error(exc)}"
            else:
                result.verified = verify_report(report, view, toolbox.seen_ids, set())
                result.status, result.error = "completed", None
                break
            messages += [
                Message(
                    role="assistant",
                    text=response.text,
                    tool_calls=response.tool_calls,
                    native=response.native,
                ),
                Message(
                    role="user",
                    text=SUBMIT_NOW,
                    tool_outputs=[
                        ToolOutput(call_id=c.id, name=c.name, content=result.error, is_error=True)
                        for c in response.tool_calls
                    ],
                ),
            ]
    except ProviderError as exc:
        result.error = str(exc)
    result.duration_s = round(time.perf_counter() - started, 2)
    return result
