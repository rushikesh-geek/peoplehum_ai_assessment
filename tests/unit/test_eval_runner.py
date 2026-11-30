"""Unit tests verifying truthful reporting in eval/run_eval.py."""

from __future__ import annotations

import json
from pathlib import Path

from eval.run_eval import run_evaluation


def test_eval_reports_missing_official_kit_truthfully(tmp_path: Path, fixtures_dir: Path) -> None:
    (tmp_path / "eval").mkdir(parents=True)
    (tmp_path / "eval" / "edge_cases.jsonl").write_text(
        (Path(__file__).resolve().parent.parent.parent / "eval" / "edge_cases.jsonl").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (tmp_path / "tests" / "fixtures").mkdir(parents=True)
    (tmp_path / "tests" / "fixtures" / "dev_non_authoritative_world.yaml").write_text(
        (fixtures_dir / "dev_non_authoritative_world.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    out_path = tmp_path / "eval" / "results" / "eval_results.json"
    report = run_evaluation(root=tmp_path, output_path=out_path)

    assert out_path.exists()
    off = report["official_evaluation"]
    assert off["status"] == "missing_official_starter_kit"
    assert off["action_accuracy"] is None
    assert off["walkthrough_success"] is None

    adv = report["adversarial_dev_fixture_suite"]
    assert adv["status"] == "completed"
    assert adv["total_cases"] == 31
    assert adv["passed_cases"] == 31
    assert adv["rule_violations"] == 0


def test_eval_replays_official_format_files_when_present(tmp_path: Path, fixtures_dir: Path) -> None:
    # Simulate official files in an isolated temp root to test replay logic
    world_data = (fixtures_dir / "dev_non_authoritative_world.yaml").read_text(encoding="utf-8")
    world_data = world_data.replace("authoritative: false", "authoritative: true")
    (tmp_path / "world.yaml").write_text(world_data, encoding="utf-8")

    (tmp_path / "eval").mkdir(parents=True)
    sample_sessions = [
        {
            "session_id": "s_eval",
            "turns": [
                {
                    "input": "go east",
                    "expected_actions": [{"type": "move", "valid": True}],
                    "expected_state": {"room": "alcove"},
                }
            ],
        }
    ]
    (tmp_path / "eval" / "sample_sessions.jsonl").write_text(
        "\n".join(json.dumps(x) for x in sample_sessions),
        encoding="utf-8",
    )
    (tmp_path / "eval" / "walkthrough.txt").write_text(
        "\n".join(
            [
                "go east",
                "buy wool cloak",
                "go west",
                "go north",
                "take brass key",
                "go south",
                "go east",
                "drop wool cloak",
                "take copper compass",
                "sell copper compass",
                "buy signal flint",
                "go west",
                "use brass key",
                "go west",
                "go up",
                "use signal flint",
            ]
        ),
        encoding="utf-8",
    )

    out_path = tmp_path / "eval" / "results" / "eval_results.json"
    report = run_evaluation(root=tmp_path, output_path=out_path)
    off = report["official_evaluation"]
    assert off["status"] == "completed"
    assert off["action_accuracy"] == 1.0
    assert off["state_match_rate"] == 1.0
    assert off["walkthrough_success"] is True
    assert off["rule_violations"] == 0
