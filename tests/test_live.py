from __future__ import annotations

import json
from pathlib import Path

import pytest

from wheel_survivor import cli
from wheel_survivor.fixtures import curated_fixtures
from wheel_survivor.matrix import run_matrix
from wheel_survivor.real_wheels import missing_real_wheels, real_wheelhouse
from wheel_survivor.runner import SuiteRunner

pytestmark = pytest.mark.live

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REAL_WH = real_wheelhouse(PROJECT_ROOT / ".runtime")
SMALL_REAL_FIXTURES = [
    item for item in curated_fixtures() if item.is_real and item.real_tier == "small"
]
SMALL_REAL_NAMES = [
    name for item in SMALL_REAL_FIXTURES for name in item.real_wheels
]


def _skip_if_missing_small():
    missing = missing_real_wheels(REAL_WH, SMALL_REAL_NAMES)
    if missing:
        pytest.skip(f"real small wheelhouse incomplete: {missing}")


def test_live_cli_run_small_real_reports(tmp_path):
    _skip_if_missing_small()
    output_dir = tmp_path / "reports"
    runtime_dir = tmp_path / "runtime"
    assert (
        cli.main(
            [
                "run",
                "--real",
                "small",
                "--output-dir",
                str(output_dir),
                "--runtime-dir",
                str(runtime_dir),
                "--real-wheelhouse",
                str(REAL_WH),
                "--quiet",
            ]
        )
        == 0
    )
    for name in (
        "corpus.json",
        "results.json",
        "failure-kinds.json",
        "summary.csv",
        "summary.md",
    ):
        assert (output_dir / name).is_file(), name
    results = json.loads((output_dir / "results.json").read_text())
    criteria = results["criteria"]
    summary = results["summary"]
    assert criteria["success"] is True
    assert criteria["all_installers_available"] is True
    assert criteria["pinned_installer_versions"] is True
    assert criteria["all_requested_fixtures_executed"] is True
    assert criteria["clean_fixtures_equivalent"] is True
    assert criteria["all_expected_failures_observed"] is True
    assert criteria["all_declared_failure_kinds_verified"] is True
    assert criteria["no_harness_errors"] is True
    assert summary["fixtures"] == 13
    assert summary["transitions"] == 26
    assert summary["failure_kinds_verified"] == 4
    assert summary["expected_failure_pairs_total"] == 12
    assert summary["expected_failure_pairs_observed"] == 12
    assert summary["harness_errors"] == 0
    assert results["proposal"]["success"] is True

    transitions = {
        (item["fixture_id"], item["installer"]): item
        for item in results["transitions"]
    }
    for fixture_id in (
        "ws-101-coowned-data-upgrade",
        "ws-102-shared-console-script-upgrade",
        "ws-103-shared-data-script-removal",
        "ws-104-coowned-data-removal",
        "real-201-pyjwt-legacy-jwt-remove",
    ):
        for installer in ("uv", "pip"):
            item = transitions[(fixture_id, installer)]
            assert item["status"] == "transition_failure", (fixture_id, installer)
            assert item["diff"]["is_equivalent"] is False
            assert item["diff"]["counts"]["only_fresh"] >= 1

    data_diff = transitions[("ws-104-coowned-data-removal", "uv")]["diff"]
    assert any(
        path.endswith("site-packages/shared/file.txt")
        for path in [entry["path"] for entry in data_diff["only_fresh"]]
    )
    script_diff = transitions[("ws-102-shared-console-script-upgrade", "pip")]["diff"]
    assert [entry["path"] for entry in script_diff["only_fresh"]] == ["bin/tool"]

    u2028_uv = transitions[("ws-105-pip-record-u2028-upgrade", "uv")]
    u2028_pip = transitions[("ws-105-pip-record-u2028-upgrade", "pip")]
    assert u2028_uv["status"] == "equivalent"
    assert u2028_pip["status"] == "transition_failure"
    assert any(
        entry["path"].endswith("site-packages/b.txt")
        for entry in u2028_pip["diff"]["only_fresh"]
    )
    assert any(
        entry["path"].endswith("pkg/a\u2028b.txt")
        for entry in u2028_pip["diff"]["only_incremental"]
    )

    phantom_uv = transitions[("ws-106-pip-phantom-record-upgrade", "uv")]
    phantom_pip = transitions[("ws-106-pip-phantom-record-upgrade", "pip")]
    assert phantom_uv["status"] == "equivalent"
    assert phantom_pip["status"] == "transition_failure"
    assert any(
        entry["path"].endswith("site-packages/victim_file.txt")
        for entry in phantom_pip["diff"]["only_fresh"]
    )

    for installer in ("uv", "pip"):
        pyjwt = transitions[("real-201-pyjwt-legacy-jwt-remove", installer)]
        missing = {
            entry["path"].rsplit("/", 1)[-1] for entry in pyjwt["diff"]["only_fresh"]
        }
        assert missing == {"__init__.py", "exceptions.py", "py.typed", "utils.py"}
    assert transitions[("real-202-pyjwt-upgrade", "uv")]["status"] == "equivalent"
    assert transitions[("real-202-pyjwt-upgrade", "pip")]["status"] == "equivalent"

    results_text = (output_dir / "results.json").read_text()
    assert "/home/moy" not in results_text
    assert "detected" in json.loads(results_text)["environment"]["uv"]
    summary_md = (output_dir / "summary.md").read_text()
    assert "Wheel Survivor upgrade-path equivalence snapshot" in summary_md
    assert "coowned-data-file-deleted" in summary_md
    assert "pip-record-line-separator-split" in summary_md
    assert "\\u2028" in summary_md


def test_live_matrix_partial_resume(tmp_path):
    runtime_dir = tmp_path / "runtime"
    checkpoint = tmp_path / "matrix-checkpoint.json"
    partial = run_matrix(
        scenarios=2,
        runtime_dir=runtime_dir,
        checkpoint=checkpoint,
        fresh=True,
        max_new=2,
    )
    assert partial["completed"] is False
    assert partial["summary"]["completed_transitions"] == 2
    assert len(partial["rows"]) == 2
    assert partial["criteria"]["health_ok"] is True
    assert partial["summary"]["harness_errors"] == 0
    assert checkpoint.exists()

    resumed = run_matrix(
        scenarios=2,
        runtime_dir=runtime_dir,
        checkpoint=checkpoint,
    )
    assert resumed["completed"] is True
    assert resumed["summary"]["completed_transitions"] == 4
    assert resumed["summary"]["collision_bearing_transitions"] == 4
    assert resumed["summary"]["harness_errors"] == 0
    assert resumed["summary"]["transition_failures"] == 4
    assert resumed["summary"]["equivalent_transitions"] == 0
    assert resumed["summary"]["kill_criterion"]["evaluated"] is False
    assert resumed["criteria"]["health_ok"] is True
    assert resumed["criteria"]["success"] is False
    assert json.loads(checkpoint.read_text())["complete"] is True


def test_live_cli_installers_probe(tmp_path, capsys):
    runtime_dir = tmp_path / "runtime"
    assert (
        cli.main(
            ["installers", "--json", "--runtime-dir", str(runtime_dir)]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["uv"]["available"] is True
    assert payload["pip"]["available"] is True
    assert payload["uv"]["detected"] == "0.11.32"
    assert payload["pip"]["detected"] == "26.3.1"


def test_live_real_opencv_variant_switch_is_equivalent(tmp_path):
    opencv_fixture = next(
        item
        for item in curated_fixtures()
        if item.id == "real-203-opencv-variant-switch"
    )
    missing = missing_real_wheels(REAL_WH, opencv_fixture.real_wheels)
    if missing:
        pytest.skip(f"OpenCV real wheels not fetched: {missing}")
    runner = SuiteRunner(
        runtime_dir=tmp_path / "runtime",
        real_wheelhouse_path=REAL_WH,
        installers=("uv", "pip"),
    )
    try:
        for installer in ("uv", "pip"):
            result = runner.evaluate_transition(opencv_fixture, installer)
            assert result["status"] == "equivalent", (installer, result)
            assert result["diff"]["is_equivalent"] is True
            assert result["diff"]["counts"]["only_fresh"] == 0
            assert result["diff"]["counts"]["only_incremental"] == 0
            assert result["diff"]["counts"]["changed"] == 0
            assert result["harness_errors"] == []
    finally:
        runner.close()
