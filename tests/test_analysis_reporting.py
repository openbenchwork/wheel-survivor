from __future__ import annotations

import csv
import json
from pathlib import Path

from wheel_survivor.analysis import (
    evaluate_criteria,
    proposal_status,
    run_curated,
    summarize_results,
    verify_suite,
)
from wheel_survivor.fixtures import curated_fixtures, fixture_by_id
from wheel_survivor.kinds import failure_kinds
from wheel_survivor.matrix import run_matrix
from wheel_survivor.reporting import export_reports, format_summary_markdown

KINDS = failure_kinds()
KIND_MAP = {kind.id: kind for kind in KINDS}
SYNTHETIC_FIXTURES = [item for item in curated_fixtures() if not item.is_real]
INSTALLERS = ("uv", "pip")


def _empty_diff() -> dict:
    return {
        "is_equivalent": True,
        "counts": {
            "only_fresh": 0,
            "only_incremental": 0,
            "changed": 0,
            "links_only_fresh": 0,
            "links_only_incremental": 0,
            "links_changed": 0,
            "dirs_only_fresh": 0,
            "dirs_only_incremental": 0,
        },
        "only_fresh": [],
        "only_incremental": [],
        "changed": [],
        "links_only_fresh": [],
        "links_only_incremental": [],
        "links_changed": [],
        "dirs_only_fresh": [],
        "dirs_only_incremental": [],
    }


def _file_item(path: str) -> dict:
    return {
        "path": path,
        "size": 1,
        "sha256": "0" * 64,
        "mode": "0o644",
        "text": None,
    }


def _full_path(suffix: str) -> str:
    if suffix.startswith("bin/"):
        return suffix
    if suffix.startswith("site-packages/"):
        return "lib/python3.12/" + suffix
    return "lib/python3.12/site-packages/" + suffix


def _diff_for_kind(kind_id: str) -> dict:
    kind = KIND_MAP[kind_id]
    diff = _empty_diff()
    diff["is_equivalent"] = False
    diff["only_fresh"] = [
        _file_item(_full_path(suffix)) for suffix in kind.expected_only_fresh_suffixes
    ]
    diff["only_incremental"] = [
        _file_item(_full_path(suffix))
        for suffix in kind.expected_only_incremental_suffixes
    ]
    diff["counts"]["only_fresh"] = len(diff["only_fresh"])
    diff["counts"]["only_incremental"] = len(diff["only_incremental"])
    return diff


def _fake_environment(*, uv="0.11.32", pip="26.3.1", available=True) -> dict:
    return {
        "project": "wheel-survivor",
        "version": "0.1.0",
        "python": "3.12.13",
        "python_requirement": "3.12",
        "platform": "test-platform",
        "machine": "x86_64",
        "cpu": "fake-cpu",
        "uv": {"pinned": "0.11.32", "detected": uv, "available": available},
        "pip": {"pinned": "26.3.1", "detected": pip, "available": available},
        "venv_creator": "uv venv --seed --python 3.12",
        "allow_blocked_installers": [],
    }


def _transition(
    fixture,
    installer: str,
    *,
    force_equivalent: bool = False,
    force_failure: bool = False,
    suffix_override: tuple[str, ...] | None = None,
    harness_errors: list[dict] | None = None,
) -> dict:
    expected = fixture.expected_failure_for(installer)
    diff = _empty_diff()
    status = "equivalent"
    if expected is not None and not force_equivalent:
        diff = _diff_for_kind(expected)
        if suffix_override is not None:
            diff["only_fresh"] = [
                _file_item(_full_path(suffix)) for suffix in suffix_override
            ]
            diff["only_incremental"] = []
            diff["counts"]["only_fresh"] = len(diff["only_fresh"])
            diff["counts"]["only_incremental"] = 0
        status = "transition_failure"
    elif force_failure:
        diff = _empty_diff()
        diff["is_equivalent"] = False
        diff["only_fresh"] = [_file_item("lib/python3.12/site-packages/unexpected.txt")]
        diff["counts"]["only_fresh"] = 1
        status = "transition_failure"
    errors = list(harness_errors or [])
    if errors:
        status = "harness_error"
    return {
        "fixture_id": fixture.id,
        "title": fixture.title,
        "tags": list(fixture.tags),
        "kind": "real" if fixture.is_real else "synthetic",
        "expected_failure_kind": expected,
        "installer": installer,
        "installer_pinned_version": "0.11.32" if installer == "uv" else "26.3.1",
        "installer_detected_version": "0.11.32" if installer == "uv" else "26.3.1",
        "status": status,
        "fresh": {"counts": {"files": 1, "symlinks": 0, "directories": 1}, "digest": "a"},
        "incremental": {"counts": {"files": 1, "symlinks": 0, "directories": 1}, "digest": "b"},
        "diff": diff,
        "commands": [
            {
                "stage": "incremental_sync_b",
                "argv": ["uv", "pip", "sync", "<runtime>/lockB.txt"],
                "returncode": 0,
                "stdout": "",
                "stderr": "",
                "duration_s": 0.0,
            }
        ],
        "harness_errors": errors,
        "duration_s": 0.01,
    }


class FakeCuratedRunner:
    def __init__(self, **overrides):
        self.real_wheelhouse = Path("/tmp/fake-wheelhouse")
        self.calls: list[tuple[str, str]] = []
        self.closed = False
        self.overrides = overrides

    def evaluate_transition(self, fixture, installer_name):
        self.calls.append((fixture.id, installer_name))
        overrides = self.overrides.get((fixture.id, installer_name), {})
        return _transition(fixture, installer_name, **overrides)

    def environment(self):
        return _fake_environment()

    def close(self):
        self.closed = True


def _fake_matrix_payload(*, equivalent: bool = False, scenarios: int = 50) -> dict:
    class _FakeMatrixRunner:
        def evaluate_transition(self, fixture, installer):
            diff = _empty_diff() if equivalent else _diff_for_kind("coowned-data-file-deleted")
            return {
                "status": "equivalent" if equivalent else "transition_failure",
                "diff": diff,
                "commands": [],
                "harness_errors": [],
                "duration_s": 0.0,
            }

        def environment(self):
            return _fake_environment()

        def close(self):
            pass

    return run_matrix(
        scenarios=scenarios,
        runtime_dir="/tmp/fake-runtime",
        checkpoint=None,
        runner=_FakeMatrixRunner(),
    )


def _verify_and_summarize(transitions):
    kinds_payload, details = verify_suite(
        transitions, SYNTHETIC_FIXTURES, INSTALLERS, KINDS
    )
    summary = summarize_results(
        transitions,
        SYNTHETIC_FIXTURES,
        INSTALLERS,
        kinds_payload["summary"],
        details,
        [],
    )
    return kinds_payload, details, summary


def _good_transitions() -> list[dict]:
    return [
        _transition(fixture, installer)
        for fixture in SYNTHETIC_FIXTURES
        for installer in INSTALLERS
    ]


def test_verify_summarize_and_criteria_success():
    transitions = _good_transitions()
    kinds_payload, details, summary = _verify_and_summarize(transitions)
    environment = _fake_environment()
    criteria = evaluate_criteria(summary, kinds_payload["summary"], environment)
    assert summary["fixtures"] == 11
    assert summary["transitions"] == 22
    assert summary["transition_failures"] == 10
    assert summary["equivalent_transitions"] == 12
    assert summary["clean_fixtures"] == 5
    assert summary["clean_fixtures_equivalent"] is True
    assert summary["expected_failure_pairs_total"] == 10
    assert summary["expected_failure_pairs_observed"] == 10
    assert summary["failure_kinds_declared"] == 4
    assert summary["failure_kinds_verified"] == 4
    assert summary["harness_errors"] == 0
    assert criteria["success"] is True
    assert criteria["pinned_installer_versions"] is True
    assert kinds_payload["summary"]["verified_ids"] == [
        "coowned-data-file-deleted",
        "coowned-generated-script-deleted",
        "pip-record-line-separator-split",
        "pip-phantom-record-entry",
    ]
    assert all(kind["verified"] for kind in kinds_payload["kinds"])
    assert details["missing"] == []
    assert details["unexpected"] == []


def test_verify_suite_missing_unexpected_suffix_harness_and_undeclared():
    transitions = _good_transitions()
    # Missing expected failure on a representative fixture.
    missing = [dict(item) for item in transitions]
    index = next(
        idx
        for idx, item in enumerate(missing)
        if item["fixture_id"] == "ws-104-coowned-data-removal"
        and item["installer"] == "uv"
    )
    missing[index] = _transition(
        fixture_by_id("ws-104-coowned-data-removal"), "uv", force_equivalent=True
    )
    kinds_payload, details, summary = _verify_and_summarize(missing)
    assert len(details["missing"]) == 1
    assert summary["expected_failure_pairs_observed"] == 9
    assert kinds_payload["summary"]["verified"] == 3
    assert evaluate_criteria(
        summary, kinds_payload["summary"], _fake_environment()
    )["success"] is False

    # Unexpected failure on a clean fixture.
    unexpected = [dict(item) for item in transitions]
    index = next(
        idx
        for idx, item in enumerate(unexpected)
        if item["fixture_id"] == "ws-001-benign-upgrade" and item["installer"] == "pip"
    )
    unexpected[index] = _transition(
        fixture_by_id("ws-001-benign-upgrade"), "pip", force_failure=True
    )
    kinds_payload, details, summary = _verify_and_summarize(unexpected)
    assert len(details["unexpected"]) == 1
    assert summary["clean_fixtures_equivalent"] is False
    assert evaluate_criteria(
        summary, kinds_payload["summary"], _fake_environment()
    )["success"] is False

    # Representative diff has the wrong path suffix.
    wrong_suffix = [dict(item) for item in transitions]
    index = next(
        idx
        for idx, item in enumerate(wrong_suffix)
        if item["fixture_id"] == "ws-104-coowned-data-removal"
        and item["installer"] == "uv"
    )
    wrong_suffix[index] = _transition(
        fixture_by_id("ws-104-coowned-data-removal"),
        "uv",
        suffix_override=("completely/wrong.txt",),
    )
    kinds_payload, details, summary = _verify_and_summarize(wrong_suffix)
    assert kinds_payload["summary"]["verified"] == 3
    assert "coowned-data-file-deleted" in kinds_payload["summary"]["unverified_ids"]
    assert evaluate_criteria(
        summary, kinds_payload["summary"], _fake_environment()
    )["success"] is False

    # Harness error.
    with_harness = [dict(item) for item in transitions]
    with_harness[0] = _transition(
        SYNTHETIC_FIXTURES[0],
        "uv",
        harness_errors=[{"stage": "incremental_sync_b", "error": "boom"}],
    )
    kinds_payload, details, summary = _verify_and_summarize(with_harness)
    assert summary["harness_errors"] == 1
    assert details["harness_errors"]
    assert evaluate_criteria(
        summary, kinds_payload["summary"], _fake_environment()
    )["success"] is False

    # Versions not pinned / installer unavailable.
    good = _verify_and_summarize(transitions)
    kinds_payload, details, summary = good
    assert (
        evaluate_criteria(
            summary, kinds_payload["summary"], _fake_environment(uv="0.0.0")
        )["pinned_installer_versions"]
        is False
    )
    unavailable = _fake_environment(available=False)
    assert (
        evaluate_criteria(summary, kinds_payload["summary"], unavailable)[
            "all_installers_available"
        ]
        is False
    )

    # Expected failure kind not declared in the supplied manifest.
    partial_kinds = [kind for kind in KINDS if kind.id != "pip-phantom-record-entry"]
    partial_payload, partial_details = verify_suite(
        transitions, SYNTHETIC_FIXTURES, INSTALLERS, partial_kinds
    )
    assert partial_details["undeclared_kinds"]
    assert partial_payload["summary"]["declared"] == 3


def test_proposal_status_and_kill_criterion_summary():
    transitions = _good_transitions()
    kinds_payload, details, summary = _verify_and_summarize(transitions)
    del details, summary
    proposal = proposal_status(kinds_payload["summary"], SYNTHETIC_FIXTURES)
    assert proposal["three_distinct_transition_failures"]["met"] is True
    assert proposal["minimized_upstream_ready_fixtures"]["met"] is True
    assert proposal["success"] is True
    assert proposal["kill_criterion_100_collision_transitions"]["evaluated"] is False

    matrix_fail = _fake_matrix_payload(equivalent=False)
    assert matrix_fail["summary"]["kill_criterion"]["evaluated"] is True
    assert matrix_fail["summary"]["kill_criterion"]["triggered"] is False
    assert matrix_fail["criteria"]["success"] is True
    with_matrix = proposal_status(
        kinds_payload["summary"], SYNTHETIC_FIXTURES, matrix_fail["summary"]
    )
    assert with_matrix["kill_criterion_100_collision_transitions"]["triggered"] is False
    assert with_matrix["kill_criterion_100_collision_transitions"]["completed_transitions"] == 100

    matrix_clean = _fake_matrix_payload(equivalent=True)
    assert matrix_clean["summary"]["kill_criterion"]["triggered"] is True
    assert matrix_clean["criteria"]["success"] is False


def test_run_curated_with_fake_runner_and_export_reports(tmp_path):
    runner = FakeCuratedRunner()
    progress: list[str] = []
    suite = run_curated(
        fixtures=SYNTHETIC_FIXTURES,
        real_mode="none",
        runner=runner,
        progress=progress.append,
    )
    assert len(runner.calls) == 22
    assert runner.closed is False
    assert progress
    assert suite["results"]["criteria"]["success"] is True
    assert suite["corpus"]["summary"]["fixtures"] == 11
    assert len(suite["corpus"]["fixtures"]) == 11
    assert suite["failure_kinds"]["summary"]["verified"] == 4
    assert suite["results"]["proposal"]["success"] is True
    # No machine-specific paths in serialized suite.
    suite_text = json.dumps(suite, ensure_ascii=False)
    assert "/home/" not in suite_text

    matrix = _fake_matrix_payload(equivalent=False, scenarios=50)
    out = tmp_path / "reports"
    export_reports(suite, out, matrix=matrix)
    for name in (
        "corpus.json",
        "results.json",
        "failure-kinds.json",
        "matrix.json",
        "summary.csv",
        "summary.md",
    ):
        assert (out / name).is_file(), name
    corpus = json.loads((out / "corpus.json").read_text())
    assert len(corpus["fixtures"]) == 11
    results = json.loads((out / "results.json").read_text())
    assert results["criteria"]["success"] is True
    kinds = json.loads((out / "failure-kinds.json").read_text())
    assert kinds["summary"]["declared"] == 4
    saved_matrix = json.loads((out / "matrix.json").read_text())
    assert saved_matrix["summary"]["completed_transitions"] == 100
    with (out / "summary.csv").open(newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0][0] == "fixture_id"
    assert len(rows) == 1 + 22
    row_by_key = {(row[0], row[4]): row for row in rows[1:]}
    assert row_by_key[("ws-104-coowned-data-removal", "uv")][6] == "transition_failure"
    assert "shared/file.txt" in row_by_key[("ws-104-coowned-data-removal", "uv")][13]
    assert row_by_key[("ws-001-benign-upgrade", "pip")][6] == "equivalent"

    markdown = (out / "summary.md").read_text()
    assert markdown == format_summary_markdown(suite, matrix=matrix)
    for needle in (
        "Project criteria",
        "Proposal status",
        "Failure kinds",
        "Fixture results",
        "Representative failure differences",
        "Collision-bearing transition matrix",
        "coowned-data-file-deleted",
        "pip-record-line-separator-split",
        "ws-105-pip-record-u2028-upgrade",
        "kill criterion",
    ):
        assert needle.lower() in markdown.lower(), needle
    # U+2028 is escaped for human-readable Markdown.
    assert "\u2028" not in markdown
    assert "\\u2028" in markdown
