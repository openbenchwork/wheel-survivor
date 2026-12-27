#!/usr/bin/env python3
"""Regenerate the resumable collision-bearing transition matrix report."""

from __future__ import annotations

import argparse
import json

from wheel_survivor.matrix import DEFAULT_MATRIX_SCENARIOS, run_matrix
from wheel_survivor.reporting import write_json


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenarios", type=int, default=DEFAULT_MATRIX_SCENARIOS)
    parser.add_argument("--runtime-dir", default=".runtime")
    parser.add_argument("--checkpoint", default=".runtime/matrix-checkpoint.json")
    parser.add_argument("--fresh", action="store_true")
    parser.add_argument("--max-new", type=int, default=None)
    parser.add_argument("--json-out", default="reports/matrix.json")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    progress = None if args.quiet else (lambda line: print(line, flush=True))
    try:
        payload = run_matrix(
            scenarios=args.scenarios,
            runtime_dir=args.runtime_dir,
            checkpoint=args.checkpoint,
            fresh=args.fresh,
            max_new=args.max_new,
            progress=progress,
        )
    except ValueError as exc:
        print(f"error: {exc}")
        return 2
    if args.json_out:
        write_json(args.json_out, payload)
    print(
        json.dumps(
            {
                "criteria": payload["criteria"],
                "summary": payload["summary"],
                "completed": payload["completed"],
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0 if payload["criteria"]["health_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
