"""Command line entry point: python -m opspilot.evaluation"""

import argparse
import sys
from pathlib import Path

from opspilot.config import get_settings
from opspilot.evaluation.report import EvaluationResult, save
from opspilot.evaluation.runner import SYSTEMS, evaluate
from opspilot.evaluation.scoring import ScenarioScore
from opspilot.providers.base import ProviderError
from opspilot.providers.factory import build_live_provider, provider_status
from opspilot.rag.retriever import build_retriever
from opspilot.simulator.scenarios import SCENARIOS


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Evaluate the agent against the baseline.")
    parser.add_argument("--provider", choices=["ollama", "anthropic"], default=None)
    parser.add_argument("--limit", type=int, default=None, help="Only run the first N scenarios.")
    parser.add_argument("--system", choices=SYSTEMS, default=None, help="Run only one system.")
    parser.add_argument("--output", type=Path, default=None, help="Directory for the results.")
    args = parser.parse_args()

    name = args.provider or settings.provider
    if name == "replay":
        print(
            "Replay is scripted, so it cannot be evaluated. Choose a live model:\n"
            "  python -m opspilot.evaluation --provider ollama\n"
            "  python -m opspilot.evaluation --provider anthropic"
        )
        return 2
    status = provider_status(settings, name)
    if not status.ready:
        print(f"{name} is not ready. {status.detail}")
        return 2
    keys = [s.key for s in SCENARIOS][: args.limit]
    partial = len(keys) < len(SCENARIOS) or args.system is not None
    # Partial runs must not replace the full result shown in the dashboard.
    output = args.output or (settings.results_dir / "partial" if partial else settings.results_dir)

    def progress(system: str, row: ScenarioScore) -> None:
        verdict = "correct" if row.root_cause_correct else "wrong"
        predicted = f"{row.predicted_category}/{row.predicted_service}"
        print(
            f"[{system}] {row.scenario}: {verdict} ({predicted}, {row.steps} steps, "
            f"{row.latency_s:.0f} s) {row.error or ''}",
            flush=True,
        )

    def checkpoint(partial_result: EvaluationResult) -> None:
        save(partial_result, checkpoints)

    try:
        provider = build_live_provider(settings, name)
    except ProviderError as exc:
        print(exc)
        return 2
    print(f"Evaluating {provider.model} on {len(keys)} scenarios")
    checkpoints = settings.data_dir / "evaluation-in-progress"
    result = evaluate(
        provider,
        build_retriever(settings),
        settings,
        keys,
        (args.system,) if args.system else SYSTEMS,
        progress,
        checkpoint,
    )
    json_path, markdown_path = save(result, output)
    print(f"Saved {json_path} and {markdown_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
