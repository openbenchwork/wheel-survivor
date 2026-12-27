#!/usr/bin/env python3
"""Regenerate curated Wheel Survivor reports and (optionally) matrix."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from wheel_survivor.analysis import proposal_status, run_curated
from wheel_survivor.fixtures import REAL_MODES, fixture_by_id
from wheel_survivor.matrix import DEFAULT_MATRIX_SCENARIOS, run_matrix
from wheel_survivor.reporting import export_reports

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default="reports")
    parser.add_argument("--runtime-dir", default=str(PROJECT_ROOT / ".runtime"))
    parser.add_argument("--real-wheelhouse", default=None)
    parser.add_argument("--real", choices=REAL_MODES, default="auto")
    parser.add_argument("--skip-matrix", action="store_true")
    parser.add_argument("--matrix-scenarios", type=int, default=DEFAULT_MATRIX_SCENARIOS)
    parser.add_argument(
        "--matrix-checkpoint",
        default=str(PROJECT_ROOT / ".runtime" / "matrix-checkpoint.json"),
    )
    parser.add_argument("--fresh-matrix", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    progress = None if args.quiet else (lambda line: print(line, flush=True))
    suite = run_curated(
        runtime_dir=args.runtime_dir,
        real_wheelhouse_path=args.real_wheelhouse,
        real_mode=args.real,
        progress=progress,
    )
    matrix = None
    if not args.skip_matrix:
        try:
            matrix = run_matrix(
                scenarios=args.matrix_scenarios,
                runtime_dir=args.runtime_dir,
                real_wheelhouse_path=args.real_wheelhouse,
                checkpoint=args.matrix_checkpoint,
                fresh=args.fresh_matrix,
                progress=progress,
            )
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    selected_fixtures = [
        fixture_by_id(item["id"]) for item in suite["corpus"]["fixtures"]
    ]
    suite["results"]["proposal"] = proposal_status(
        suite["failure_kinds"]["summary"],
        [item for item in selected_fixtures if item is not None],
        matrix["summary"] if matrix is not None else None,
    )
    output_dir = Path(args.output_dir)
    export_reports(suite, output_dir, matrix=matrix)
    output = {
        "criteria": suite["results"]["criteria"],
        "summary": {
            key: suite["results"]["summary"][key]
            for key in (
                "fixtures",
                "transitions",
                "equivalent_transitions",
                "transition_failures",
                "harness_errors",
                "clean_fixtures_equivalent",
                "expected_failure_pairs_observed",
                "expected_failure_pairs_total",
                "failure_kinds_declared",
                "failure_kinds_verified",
            )
        },
        "matrix": (
            {
                "criteria": matrix["criteria"],
                "kill_criterion": matrix["summary"]["kill_criterion"],
                "summary": {
                    key: matrix["summary"][key]
                    for key in (
                        "scenarios",
                        "completed_transitions",
                        "collision_bearing_transitions",
                        "equivalent_transitions",
                        "transition_failures",
                        "harness_errors",
                    )
                },
            }
            if matrix is not None
            else None
        ),
    }
    print(json.dumps(output, indent=2, ensure_ascii=False))
    curated_ok = bool(suite["results"]["criteria"]["success"])
    matrix_ok = matrix is None or bool(matrix["criteria"]["success"])
    return 0 if curated_ok and matrix_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
