"""Command-line interface for wheel-survivor."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .analysis import run_curated
from .fixtures import (
    REAL_MODES,
    curated_fixtures,
    fixture_by_id,
)
from .matrix import DEFAULT_MATRIX_SCENARIOS, run_matrix
from .reporting import export_reports, write_json
from .runner import INSTALLERS, SuiteRunner
from .wheels import build_wheel, write_lock


def _runtime_dir(args: argparse.Namespace) -> Path:
    return Path(getattr(args, "runtime_dir", ".runtime"))


def _cmd_installers(args: argparse.Namespace) -> int:
    runtime_dir = _runtime_dir(args)
    runner = SuiteRunner(runtime_dir=runtime_dir)
    # Probe pip via a throwaway seeded venv so the command reports actuals.
    if runner.installers["uv"].available:
        probe = Path(runtime_dir) / "work" / "probe-venv"
        try:
            from .installers import remove_tree

            runner.installers["pip"].create_venv(probe, [])
        finally:
            from .installers import remove_tree

            remove_tree(probe)
    environment = runner.environment()
    payload = {
        "uv": environment["uv"],
        "pip": environment["pip"],
        "python": environment["python"],
        "venv_creator": environment["venv_creator"],
    }
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(
            f"uv  pinned={environment['uv']['pinned']} detected={environment['uv']['detected']} "
            f"available={environment['uv']['available']}"
        )
        print(
            f"pip pinned={environment['pip']['pinned']} detected={environment['pip']['detected']} "
            f"available={environment['pip']['available']}"
        )
        print(f"python {environment['python']}; venv creator: {environment['venv_creator']}")
    return 0 if (environment["uv"]["available"] and environment["pip"]["available"]) else 1


def _cmd_list(args: argparse.Namespace) -> int:
    fixtures = list(curated_fixtures())
    if args.tag:
        fixtures = [item for item in fixtures if args.tag in item.tags]
    if args.json:
        print(
            json.dumps(
                [item.to_dict(include_wheels=False) for item in fixtures],
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0
    for item in fixtures:
        kind = "real" if item.is_real else "synthetic"
        expected = ",".join(
            f"{installer}:{kind_id}" for installer, kind_id in item.expected_failures
        )
        print(
            f"{item.id:48} {kind:9} {','.join(item.tags):34} "
            f"expected={expected or '-':45} {item.title}"
        )
    print(f"\n{len(fixtures)} curated fixture(s)")
    return 0


def _cmd_show(args: argparse.Namespace) -> int:
    fixture = fixture_by_id(args.id)
    if fixture is None:
        print(f"error: unknown fixture id: {args.id}", file=sys.stderr)
        return 2
    payload = fixture.to_dict(include_wheels=True)
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0
    print(f"{fixture.id}: {fixture.title}")
    print(f"  description: {fixture.description}")
    print(f"  tags: {', '.join(fixture.tags)}")
    print("  lock A: " + ", ".join(f"{n}=={v}" for n, v in fixture.lock_a))
    print("  lock B: " + ", ".join(f"{n}=={v}" for n, v in fixture.lock_b))
    print(
        "  expected failures: "
        + (
            ", ".join(f"{i} -> {k}" for i, k in fixture.expected_failures)
            or "none (control)"
        )
    )
    if fixture.wheels:
        print(
            "  synthetic wheels: "
            + ", ".join(f"{w.name}=={w.version}" for w in fixture.wheels)
        )
    if fixture.real_wheels:
        print("  real wheels:")
        for name in fixture.real_wheels:
            print(f"    {name}")
    collisions = payload["collisions"]
    if collisions:
        print("  duplicate installed destinations:")
        for item in collisions:
            print(
                f"    {item['lock']} {item['path']} <- {', '.join(item['owners'])}"
            )
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    installers = [args.installer] if args.installer else list(INSTALLERS)
    progress = None if args.quiet else (lambda line: print(line, flush=True))
    suite = run_curated(
        runtime_dir=_runtime_dir(args),
        real_wheelhouse_path=args.real_wheelhouse,
        real_mode=args.real,
        installers=installers,
        progress=progress,
        keep_work=args.keep_work,
    )
    output_dir = Path(args.output_dir)
    export_reports(suite, output_dir)
    summary = suite["results"]["summary"]
    output = {
        "criteria": suite["results"]["criteria"],
        "summary": {
            key: summary[key]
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
    }
    print(json.dumps(output, indent=2, ensure_ascii=False))
    return 0 if suite["results"]["criteria"]["success"] else 1


def _cmd_matrix(args: argparse.Namespace) -> int:
    progress = None if args.quiet else (
        lambda line: print(line, file=sys.stderr, flush=True)
    )
    try:
        payload = run_matrix(
            scenarios=args.scenarios,
            installers=list(INSTALLERS),
            runtime_dir=_runtime_dir(args),
            checkpoint=args.checkpoint,
            fresh=args.fresh,
            max_new=args.max_new,
            progress=progress,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json_out:
        write_json(args.json_out, payload)
    output = {
        key: payload[key]
        for key in (
            "settings",
            "summary",
            "criteria",
            "completed",
            "started_at",
            "updated_at",
        )
    }
    print(json.dumps(output, indent=2, ensure_ascii=False))
    healthy = bool(
        payload["criteria"]["all_scenarios_collision_bearing"]
        and payload["criteria"]["no_harness_errors"]
    )
    return 0 if healthy else 1


def _cmd_materialize(args: argparse.Namespace) -> int:
    fixture = fixture_by_id(args.id)
    if fixture is None:
        print(f"error: unknown fixture id: {args.id}", file=sys.stderr)
        return 2
    if fixture.is_real:
        print(
            "error: real-wheel fixtures require fetch_real_wheels.py; "
            "materialize is for minimal synthetic fixtures",
            file=sys.stderr,
        )
        return 2
    target = Path(args.output_dir)
    target.mkdir(parents=True, exist_ok=True)
    wheelhouse = target / "wheels"
    wheelhouse.mkdir(parents=True, exist_ok=True)
    for spec in fixture.wheels:
        build_wheel(wheelhouse, spec)
    write_lock(target / "lockA.txt", fixture.lock_a)
    write_lock(target / "lockB.txt", fixture.lock_b)
    expected = "\n".join(
        f"- `{installer}`: expected transition failure `{kind}`"
        for installer, kind in fixture.expected_failures
    ) or "- Expected: clean equivalent transition"
    readme = (
        f"# {fixture.id}\n\n"
        f"{fixture.title}\n\n"
        f"{fixture.description}\n\n"
        f"## Locks\n\n"
        f"- `lockA.txt`: {', '.join(f'{n}=={v}' for n, v in fixture.lock_a)}\n"
        f"- `lockB.txt`: {', '.join(f'{n}=={v}' for n, v in fixture.lock_b)}\n\n"
        f"## Expected\n\n{expected}\n\n"
        "## Reproduce with uv\n\n"
        "```bash\n"
        "uv venv --seed --python 3.12 fresh-venv\n"
        "uv pip sync lockB.txt --no-index --find-links wheels --link-mode copy "
        "--python fresh-venv/bin/python\n"
        "uv venv --seed --python 3.12 inc-venv\n"
        "uv pip sync lockA.txt --no-index --find-links wheels --link-mode copy "
        "--python inc-venv/bin/python\n"
        "uv pip sync lockB.txt --no-index --find-links wheels --link-mode copy "
        "--python inc-venv/bin/python\n"
        "```\n\n"
        "## Reproduce with pip\n\n"
        "```bash\n"
        "uv venv --seed --python 3.12 fresh-venv\n"
        "fresh-venv/bin/python -m pip install --no-index --find-links wheels "
        "--no-cache-dir --no-compile -r lockB.txt\n"
        "uv venv --seed --python 3.12 inc-venv\n"
        "inc-venv/bin/python -m pip install --no-index --find-links wheels "
        "--no-cache-dir --no-compile -r lockA.txt\n"
        "# uninstall packages removed from lockB, then install lockB\n"
        "inc-venv/bin/python -m pip uninstall -y <removed-packages>\n"
        "inc-venv/bin/python -m pip install --no-index --find-links wheels "
        "--no-cache-dir --no-compile -r lockB.txt\n"
        "```\n\n"
        "Run `wheel-survivor run --real none` or the full harness for an "
        "automated diff report.\n"
    )
    (target / "README.md").write_text(readme, encoding="utf-8")
    print(f"materialized {fixture.id} in {target}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wheel-survivor",
        description="Upgrade-path equivalence tests for Python wheel ownership.",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    installers_parser = sub.add_parser(
        "installers", help="Probe uv/pip availability and versions."
    )
    installers_parser.add_argument("--runtime-dir", default=".runtime")
    installers_parser.add_argument("--json", action="store_true")
    installers_parser.set_defaults(handler=_cmd_installers)

    list_parser = sub.add_parser("list", help="List curated fixtures.")
    list_parser.add_argument("--tag", help="Filter by tag.")
    list_parser.add_argument("--json", action="store_true")
    list_parser.set_defaults(handler=_cmd_list)

    show_parser = sub.add_parser("show", help="Show one curated fixture.")
    show_parser.add_argument("id")
    show_parser.add_argument("--json", action="store_true")
    show_parser.set_defaults(handler=_cmd_show)

    run_parser = sub.add_parser("run", help="Run curated upgrade-path fixtures.")
    run_parser.add_argument("--output-dir", default="reports")
    run_parser.add_argument("--runtime-dir", default=".runtime")
    run_parser.add_argument("--real-wheelhouse", default=None)
    run_parser.add_argument("--real", choices=REAL_MODES, default="auto")
    run_parser.add_argument("--installer", choices=list(INSTALLERS), default=None)
    run_parser.add_argument("--quiet", action="store_true")
    run_parser.add_argument("--keep-work", action="store_true")
    run_parser.set_defaults(handler=_cmd_run)

    matrix_parser = sub.add_parser(
        "matrix", help="Run the resumable collision-bearing transition matrix."
    )
    matrix_parser.add_argument("--scenarios", type=int, default=DEFAULT_MATRIX_SCENARIOS)
    matrix_parser.add_argument("--runtime-dir", default=".runtime")
    matrix_parser.add_argument("--checkpoint", default=".runtime/matrix-checkpoint.json")
    matrix_parser.add_argument("--fresh", action="store_true")
    matrix_parser.add_argument("--max-new", type=int, default=None)
    matrix_parser.add_argument("--json-out", default=None)
    matrix_parser.add_argument("--quiet", action="store_true")
    matrix_parser.set_defaults(handler=_cmd_matrix)

    materialize_parser = sub.add_parser(
        "materialize", help="Write a minimal synthetic fixture with repro instructions."
    )
    materialize_parser.add_argument("id")
    materialize_parser.add_argument("--output-dir", required=True)
    materialize_parser.set_defaults(handler=_cmd_materialize)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
