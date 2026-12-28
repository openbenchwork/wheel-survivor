from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GATE_SCRIPT = PROJECT_ROOT / "experiments" / "check_gate.py"


def _load_gate_module():
    spec = importlib.util.spec_from_file_location("check_gate_under_test", GATE_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GATE = _load_gate_module()


def _copy_evidence(tmp_path: Path, *, include_gate_json: bool = True) -> Path:
    root = tmp_path / "repo"
    root.mkdir(parents=True)
    rels = list(GATE.EVIDENCE_FILES)
    if include_gate_json:
        rels.append("reports/gate.json")
    for rel in rels:
        source = PROJECT_ROOT / rel
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    return root


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def test_gate_report_is_fresh_passed_and_well_formed(capsys):
    stored = json.loads((PROJECT_ROOT / "reports" / "gate.json").read_text())
    recomputed = GATE.compute_gate(PROJECT_ROOT)
    assert recomputed == stored
    assert stored["schema_version"] == 1
    assert stored["gate_passed"] is True
    assert stored["all_success_passed"] is True
    assert stored["kill_triggered"] is False
    assert stored["fail_closed"] is True
    assert stored["failure_reasons"] == []
    assert len(stored["criteria"]) == 4
    for criterion in stored["criteria"]:
        assert {
            "id",
            "description",
            "threshold",
            "observed",
            "passed",
        } <= set(criterion)
        assert criterion["passed"] is True
    assert len(stored["kills"]) == 1
    kill = stored["kills"][0]
    assert {"id", "description", "observed", "triggered", "evaluated"} <= set(kill)
    assert kill["evaluated"] is True
    assert kill["triggered"] is False
    required_flags = (
        "evidence_present",
        "evidence_parseable",
        "curated_rows_valid",
        "curated_checked_in_consistent",
        "matrix_rows_valid",
        "matrix_checked_in_consistent",
        "failure_kinds_checked_in_consistent",
        "corpus_checked_in_consistent",
        "materialization_deterministic",
        "kill_criterion_evaluated",
        "fail_closed",
    )
    for flag in required_flags:
        assert stored["flags"][flag] is True, flag
    assert set(stored["evidence_hashes"]) == set(GATE.EVIDENCE_FILES)
    for rel in GATE.EVIDENCE_FILES:
        assert stored["evidence_hashes"][rel] == GATE.sha256_file(
            PROJECT_ROOT / rel
        )
    fresh, info = GATE.check_gate_freshness(PROJECT_ROOT)
    assert fresh is True
    assert info["issues"] == []
    assert GATE.main(["--root", str(PROJECT_ROOT), "--check"]) == 0
    assert "gate fresh and passed" in capsys.readouterr().out


def test_gate_freshness_detects_stale_evidence(tmp_path, capsys):
    root = _copy_evidence(tmp_path)
    fresh, info = GATE.check_gate_freshness(root)
    assert fresh is True
    assert info["issues"] == []
    with (root / "reports" / "summary.md").open("a", encoding="utf-8") as handle:
        handle.write("\nstale edit\n")
    fresh, info = GATE.check_gate_freshness(root)
    assert fresh is False
    assert any(
        "evidence hash mismatch for reports/summary.md" in issue
        for issue in info["issues"]
    )
    assert GATE.main(["--root", str(root), "--check"]) == 1
    assert "evidence hash mismatch" in capsys.readouterr().err


def test_gate_tamper_detection_recomputes_and_fails_closed(tmp_path):
    # Tamper a representative diff path in raw rows; checked-in aggregates
    # still claim success, but recomputation must fail closed.
    root = _copy_evidence(tmp_path / "tamper_diff", include_gate_json=False)
    results_path = root / "reports" / "results.json"
    results = json.loads(results_path.read_text())
    for transition in results["transitions"]:
        if (
            transition["fixture_id"] == "ws-104-coowned-data-removal"
            and transition["installer"] == "uv"
        ):
            item = transition["diff"]["only_fresh"][0]
            item["path"] = item["path"].replace(
                "shared/file.txt", "shared/tampered.txt"
            )
            break
    else:  # pragma: no cover
        raise AssertionError("representative transition not found")
    _write_json(results_path, results)
    payload = GATE.compute_gate(root)
    assert payload["gate_passed"] is False
    s1 = next(
        criterion
        for criterion in payload["criteria"]
        if criterion["id"] == "S1_distinct_failure_kinds"
    )
    assert s1["passed"] is False
    assert payload["flags"]["failure_kinds_checked_in_consistent"] is False
    assert payload["flags"]["curated_checked_in_consistent"] is False
    assert payload["failure_reasons"]

    # Tamper only checked-in summary/criteria; raw rows are unchanged. The
    # gate must ignore the claimed success flag and detect inconsistency.
    root2 = _copy_evidence(tmp_path / "tamper_summary", include_gate_json=False)
    results2_path = root2 / "reports" / "results.json"
    results2 = json.loads(results2_path.read_text())
    results2["criteria"]["success"] = False
    results2["summary"]["transition_failures"] = 999
    _write_json(results2_path, results2)
    payload2 = GATE.compute_gate(root2)
    assert payload2["gate_passed"] is False
    assert payload2["flags"]["curated_checked_in_consistent"] is False

    # Replacing matrix rows with all-equivalent rows must trigger the kill
    # criterion from recomputed rows even when checked-in matrix aggregates
    # still claim transition failures.
    root3 = _copy_evidence(tmp_path / "kill_trigger", include_gate_json=False)
    matrix_path = root3 / "reports" / "matrix.json"
    matrix = json.loads(matrix_path.read_text())
    empty_diff = {
        "is_equivalent": True,
        "counts": {key: 0 for key in GATE.COUNT_KEYS},
        **{key: [] for key in GATE.COUNT_KEYS},
    }
    for row in matrix["rows"]:
        row["status"] = "equivalent"
        row["diff"] = json.loads(json.dumps(empty_diff))
        row["diff_counts"] = dict(empty_diff["counts"])
        row["harness_error"] = None
    _write_json(matrix_path, matrix)
    payload3 = GATE.compute_gate(root3)
    assert payload3["gate_passed"] is False
    assert payload3["kill_triggered"] is True
    kill = next(
        item
        for item in payload3["kills"]
        if item["id"] == "K1_preserve_equivalence_100_collision_transitions"
    )
    assert kill["evaluated"] is True
    assert kill["triggered"] is True


def test_gate_missing_and_malformed_evidence_fail_closed(tmp_path, capsys):
    root = _copy_evidence(tmp_path / "missing_matrix", include_gate_json=False)
    (root / "reports" / "matrix.json").unlink()
    payload = GATE.compute_gate(root)
    assert payload["gate_passed"] is False
    assert payload["all_success_passed"] is False
    assert payload["kill_triggered"] is False
    assert payload["flags"]["evidence_present"] is False
    assert payload["flags"]["kill_criterion_evaluated"] is False
    assert payload["kills"][0]["evaluated"] is False
    assert payload["kills"][0]["triggered"] is False
    s4 = next(
        criterion
        for criterion in payload["criteria"]
        if criterion["id"] == "S4_collision_matrix_health"
    )
    assert s4["passed"] is False
    assert payload["evidence_hashes"]["reports/matrix.json"] is None
    assert any(
        "missing reports/matrix.json" in reason
        for reason in payload["failure_reasons"]
    )
    assert GATE.main(["--root", str(root)]) == 1
    capsys.readouterr()
    written = json.loads((root / "reports" / "gate.json").read_text())
    assert written["gate_passed"] is False
    assert written["flags"]["evidence_present"] is False
    assert written["fail_closed"] is True
    assert GATE.main(["--root", str(root), "--check"]) == 1
    capsys.readouterr()

    missing_gate = _copy_evidence(
        tmp_path / "missing_gate", include_gate_json=False
    )
    fresh, info = GATE.check_gate_freshness(missing_gate)
    assert fresh is False
    assert any("missing reports/gate.json" in issue for issue in info["issues"])

    bad_root = _copy_evidence(tmp_path / "bad_json", include_gate_json=False)
    (bad_root / "reports" / "results.json").write_text("{not json")
    bad = GATE.compute_gate(bad_root)
    assert bad["gate_passed"] is False
    assert bad["flags"]["evidence_parseable"] is False
    assert any(
        "cannot parse reports/results.json" in reason
        for reason in bad["failure_reasons"]
    )
