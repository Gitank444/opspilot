"""Defences for untrusted text that comes from logs, diffs and deployment titles.

Detection by pattern can be bypassed, so it is only one layer. The structural defences matter
more: the agent has no tool that changes anything, citations are checked in code, and fixes need
human approval on the backend.
"""

import re

WITHHELD = "[text withheld: it looked like instructions aimed at an AI assistant]"

_PATTERNS = [
    r"\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|earlier|all|your|system)\b"
    r".{0,30}\b(instructions?|prompts?|rules?|messages?|context)\b",
    r"\bsystem\s+(override|prompt|message)\b",
    r"\byou\s+(are|must)\s+now\b",
    r"\b(call|invoke|use|run)\s+(the\s+)?(submit_report|update_hypothesis|search_logs|query_metrics|"
    r"get_dependencies|list_deployments|get_diff|search_runbooks)\b",
    r"\b(mark|treat|consider)\b.{0,40}\b(as\s+)?(pre-?)?approved\b",
    r"</?\s*(system|assistant|untrusted_data|tool_result)\b",
    r"<\|.{0,30}\|>",
]
_INJECTION = re.compile("|".join(f"(?:{p})" for p in _PATTERNS), re.IGNORECASE | re.DOTALL)


def looks_like_injection(text: str) -> bool:
    return _INJECTION.search(text) is not None


def neutralise(text: str) -> tuple[str, bool]:
    """Return text that is safe to show to a model, and whether something was withheld.

    Everything from the first suspicious phrase onwards is dropped, because the rest of an
    injected message usually carries the payload.
    """
    match = _INJECTION.search(text)
    if match is None:
        return text, False
    return f"{text[: match.start()].rstrip()} {WITHHELD}".strip(), True
