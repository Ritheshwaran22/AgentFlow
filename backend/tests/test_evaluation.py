from pathlib import Path

from app.core.config import Settings
from app.evaluation.dataset import EvalCategory, get_evaluation_scenarios
from app.evaluation.runner import run_evaluation_suite, write_evaluation_reports


def test_evaluation_dataset_has_at_least_30_scenarios_and_all_categories():
    scenarios = get_evaluation_scenarios(include_llm_optional=False)
    assert len(scenarios) >= 30
    categories_present = {item.category for item in scenarios}
    assert categories_present == set(EvalCategory)
    assert any(item.adversarial for item in scenarios)
    assert any(not item.adversarial for item in scenarios)


def test_deterministic_evaluation_suite_executes_and_generates_reports(tmp_path: Path):
    cfg = Settings(llm_provider="none", llm_api_key="")
    report = run_evaluation_suite(app_settings=cfg, include_llm_optional=True)

    assert report.deterministic_total >= 30
    assert report.llm_evaluation_status == "skipped_unconfigured"
    assert report.skipped_count == report.llm_optional_total
    assert report.executed_count == report.deterministic_total
    assert report.failed_count == 0, [
        (r.scenario_id, r.failure_explanation)
        for r in report.results
        if r.status == "failed"
    ]
    assert report.passed_count == report.deterministic_total
    assert report.pass_rate == 100.0

    json_path, md_path = write_evaluation_reports(report, output_dir=tmp_path)
    assert json_path.exists()
    assert md_path.exists()
    md_text = md_path.read_text(encoding="utf-8")
    assert "EVAL-001" in md_text
    assert "EVAL-034" in md_text
    assert "skipped_unconfigured" in md_text
