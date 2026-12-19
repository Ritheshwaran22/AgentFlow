from typing import Any

__all__ = [
    "EvalCategory",
    "EvaluationReport",
    "EvaluationScenario",
    "ScenarioResult",
    "get_evaluation_scenarios",
    "render_markdown_report",
    "run_evaluation_suite",
    "write_evaluation_reports",
]


def __getattr__(name: str) -> Any:
    if name in ("EvalCategory", "EvaluationScenario", "get_evaluation_scenarios"):
        from app.evaluation import dataset

        return getattr(dataset, name)
    if name in (
        "EvaluationReport",
        "ScenarioResult",
        "render_markdown_report",
        "run_evaluation_suite",
        "write_evaluation_reports",
    ):
        from app.evaluation import runner

        return getattr(runner, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
