"""Unit tests verifying HTTP evaluation runner and truthful 3-section output."""

from __future__ import annotations

from pathlib import Path

from eval.run_eval import _critical_gates_passed, run_evaluation


def test_http_eval_runner_passes_candidate_and_adversarial_suites(
    project_root: Path, tmp_path: Path
) -> None:
    out_path = tmp_path / "eval_results.json"
    report = run_evaluation(root=project_root, output_path=out_path)

    assert out_path.exists()
    assert _critical_gates_passed(report) is True

    cand = report["candidate_authored_evaluation"]
    assert cand["status"] == "completed"
    assert cand["sessions_count"] == 5
    assert cand["sample_turns_evaluated"] == 61
    assert cand["action_accuracy"] == 1.0
    assert cand["state_match_rate"] == 1.0
    assert cand["rule_violations"] == 0
    assert cand["walkthrough_success"] is True

    adv = report["adversarial_evaluation"]
    assert adv["status"] == "completed"
    assert adv["rule_violations"] == 0
    assert adv["passed_cases"] == adv["total_cases"]
    assert adv["total_cases"] >= 50

    off = report["official_starter_kit_evaluation"]
    assert off["status"] == "unavailable_not_supplied"
    assert off["action_accuracy"] is None
    assert off["walkthrough_success"] is None


def test_critical_gates_fail_on_rule_violation_or_low_accuracy() -> None:
    bad_report = {
        "candidate_authored_evaluation": {
            "status": "completed",
            "rule_violations": 1,
            "walkthrough_success": True,
            "action_accuracy": 1.0,
        },
        "adversarial_evaluation": {
            "rule_violations": 0,
            "passed_cases": 53,
            "total_cases": 53,
        },
    }
    assert _critical_gates_passed(bad_report) is False
