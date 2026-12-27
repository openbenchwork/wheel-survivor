from __future__ import annotations

import json

import pytest

from wheel_survivor.matrix import run_matrix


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


def _failure_diff() -> dict:
    diff = _empty_diff()
    diff["is_equivalent"] = False
    diff["only_fresh"] = [
        {
            "path": "lib/python3.12/site-packages/shared/file.txt",
            "size": 1,
            "sha256": "0" * 64,
            "mode": "0o644",
            "text": None,
        }
    ]
    diff["counts"]["only_fresh"] = 1
    return diff


class FakeMatrixRunner:
    def __init__(self, mode: str = "failure"):
        self.mode = mode
        self.calls: list[tuple[str, str]] = []
        self.closed = False

    def evaluate_transition(self, fixture, installer_name):
        self.calls.append((fixture.id, installer_name))
        if self.mode == "equivalent":
            status = "equivalent"
            diff = _empty_diff()
        elif self.mode == "uv-failure":
            status = "transition_failure" if installer_name == "uv" else "equivalent"
            diff = _failure_diff() if installer_name == "uv" else _empty_diff()
        elif self.mode == "harness-error":
            status = "harness_error"
            diff = None
        else:
            status = "transition_failure"
            diff = _failure_diff()
        return {
            "status": status,
            "diff": diff,
            "commands": [],
            "harness_errors": (
                [{"stage": "incremental_sync_b", "error": "fake boom"}]
                if status == "harness_error"
                else []
            ),
            "duration_s": 0.0,
        }

    def environment(self):
        return {
            "python": "3.12.13",
            "platform": "test",
            "cpu": "fake",
            "uv": {"pinned": "0.11.32", "detected": "0.11.32", "available": True},
            "pip": {"pinned": "26.3.1", "detected": "26.3.1", "available": True},
            "venv_creator": "uv venv --seed --python 3.12",
        }

    def close(self):
        self.closed = True


def test_matrix_checkpoint_resume_partial_and_validation(tmp_path):
    checkpoint = tmp_path / "matrix-checkpoint.json"
    runner = FakeMatrixRunner("failure")
    progress: list[str] = []
    partial = run_matrix(
        scenarios=2,
        runtime_dir=tmp_path / "runtime",
        checkpoint=checkpoint,
        fresh=True,
        max_new=2,
        runner=runner,
        progress=progress.append,
    )
    assert partial["completed"] is False
    assert partial["summary"]["scenarios"] == 2
    assert partial["summary"]["expected_transitions"] == 4
    assert partial["summary"]["completed_transitions"] == 2
    assert partial["summary"]["collision_bearing_transitions"] == 2
    assert len(partial["rows"]) == 2
    assert partial["criteria"]["health_ok"] is True
    assert partial["criteria"]["success"] is False
    assert partial["summary"]["kill_criterion"]["evaluated"] is False
    assert progress
    assert runner.closed is False
    saved = json.loads(checkpoint.read_text())
    assert saved["processed"] == 2
    assert saved["complete"] is False
    assert len(saved["rows"]) == 2

    resumed_runner = FakeMatrixRunner("failure")
    resumed = run_matrix(
        scenarios=2,
        runtime_dir=tmp_path / "runtime",
        checkpoint=checkpoint,
        runner=resumed_runner,
    )
    assert resumed["completed"] is True
    assert resumed["summary"]["completed_transitions"] == 4
    assert len(resumed["rows"]) == 4
    assert resumed["summary"]["transition_failures"] == 4
    assert resumed["criteria"]["health_ok"] is True
    assert resumed["criteria"]["success"] is False  # fewer than 100 transitions
    assert len(resumed_runner.calls) == 2
    assert json.loads(checkpoint.read_text())["processed"] == 4

    # Re-running a completed checkpoint does no work.
    idle_runner = FakeMatrixRunner("failure")
    idle = run_matrix(
        scenarios=2,
        runtime_dir=tmp_path / "runtime",
        checkpoint=checkpoint,
        runner=idle_runner,
    )
    assert idle_runner.calls == []
    assert idle["summary"]["completed_transitions"] == 4

    # Configuration mismatch and invalid data are rejected.
    with pytest.raises(ValueError, match="configuration"):
        run_matrix(
            scenarios=3,
            checkpoint=checkpoint,
            runner=idle_runner,
        )
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    with pytest.raises(ValueError, match="cannot read"):
        run_matrix(scenarios=1, checkpoint=bad, runner=idle_runner)
    bad.write_text(json.dumps({"scenarios": 1, "rows": "nope"}))
    with pytest.raises(ValueError, match="invalid"):
        run_matrix(scenarios=1, checkpoint=bad, runner=idle_runner)
    with pytest.raises(ValueError):
        run_matrix(scenarios=-1, runner=idle_runner)
    with pytest.raises(ValueError):
        run_matrix(scenarios=1, max_new=-1, runner=idle_runner)

    # Fresh resets the checkpoint.
    fresh_runner = FakeMatrixRunner("failure")
    fresh = run_matrix(
        scenarios=1,
        runtime_dir=tmp_path / "runtime",
        checkpoint=checkpoint,
        fresh=True,
        runner=fresh_runner,
    )
    assert len(fresh_runner.calls) == 2
    assert fresh["summary"]["completed_transitions"] == 2
    assert json.loads(checkpoint.read_text())["scenarios"] == 1

    # max_new=0 leaves a fresh checkpoint untouched.
    zero_cp = tmp_path / "zero.json"
    zero_runner = FakeMatrixRunner("failure")
    zero = run_matrix(
        scenarios=1,
        checkpoint=zero_cp,
        max_new=0,
        runner=zero_runner,
    )
    assert zero_runner.calls == []
    assert zero["summary"]["completed_transitions"] == 0
    assert zero_cp.exists()


def test_matrix_kill_criterion_at_100_transitions():
    failure_runner = FakeMatrixRunner("failure")
    payload = run_matrix(
        scenarios=50,
        checkpoint=None,
        runner=failure_runner,
    )
    assert len(failure_runner.calls) == 100
    summary = payload["summary"]
    assert summary["scenarios"] == 50
    assert summary["completed_transitions"] == 100
    assert summary["collision_bearing_transitions"] == 100
    assert summary["transition_failures"] == 100
    assert summary["harness_errors"] == 0
    assert summary["by_installer"]["uv"]["transition_failure"] == 50
    assert summary["by_installer"]["pip"]["transition_failure"] == 50
    assert summary["kill_criterion"]["evaluated"] is True
    assert summary["kill_criterion"]["all_equivalent"] is False
    assert summary["kill_criterion"]["triggered"] is False
    assert payload["criteria"]["success"] is True
    assert payload["criteria"]["health_ok"] is True
    assert payload["criteria"]["transition_failures_found"] is True
    assert payload["criteria"]["kill_criterion_triggered"] is False
    assert payload["rows"][0]["diff_counts"] == {
        "only_fresh": 1,
        "only_incremental": 0,
        "changed": 0,
        "links_only_fresh": 0,
        "links_only_incremental": 0,
        "links_changed": 0,
        "dirs_only_fresh": 0,
        "dirs_only_incremental": 0,
    }

    clean_runner = FakeMatrixRunner("equivalent")
    clean = run_matrix(scenarios=50, checkpoint=None, runner=clean_runner)
    assert clean["summary"]["transition_failures"] == 0
    assert clean["summary"]["equivalent_transitions"] == 100
    assert clean["summary"]["kill_criterion"]["evaluated"] is True
    assert clean["summary"]["kill_criterion"]["all_equivalent"] is True
    assert clean["summary"]["kill_criterion"]["triggered"] is True
    assert clean["criteria"]["success"] is False
    assert clean["criteria"]["kill_criterion_triggered"] is True

    mixed_runner = FakeMatrixRunner("uv-failure")
    mixed = run_matrix(scenarios=50, checkpoint=None, runner=mixed_runner)
    assert mixed["summary"]["by_installer"]["uv"]["transition_failure"] == 50
    assert mixed["summary"]["by_installer"]["pip"]["equivalent"] == 50
    assert mixed["criteria"]["success"] is True

    error_runner = FakeMatrixRunner("harness-error")
    error_payload = run_matrix(scenarios=1, checkpoint=None, runner=error_runner)
    assert error_payload["summary"]["harness_errors"] == 2
    assert error_payload["criteria"]["health_ok"] is False
    assert error_payload["criteria"]["success"] is False
    assert error_payload["rows"][0]["harness_error"]
