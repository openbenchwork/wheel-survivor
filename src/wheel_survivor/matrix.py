"""Deterministic collision-bearing transition matrix for the kill criterion."""

from __future__ import annotations

import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from . import __version__
from .fixtures import Fixture, collision_summary
from .kinds import STATUS_DESCRIPTIONS
from .runner import INSTALLERS, SuiteRunner
from .snapshot import compact_diff
from .versions import PROJECT_NAME
from .wheels import WheelSpec, make_wheel_spec

MATRIX_TEMPLATES = (
    "remove-data-owner",
    "upgrade-drops-data",
    "remove-console-script-owner",
    "upgrade-drops-console-script",
    "remove-data-script-owner",
    "upgrade-drops-one-of-two-files",
    "remove-data-and-script-owner",
    "remove-data-owner-with-extras",
    "remove-all-data-owners",
    "replace-shared-owners-with-new-package",
)

DEFAULT_MATRIX_SCENARIOS = 60


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _spec(name: str, version: str, files: dict[str, str], **kwargs: Any) -> WheelSpec:
    return make_wheel_spec(name, version, files, **kwargs)


def _matrix_fixture(index: int) -> Fixture:
    template = MATRIX_TEMPLATES[index % len(MATRIX_TEMPLATES)]
    variant = index // len(MATRIX_TEMPLATES)
    slug = f"m{index:03d}"
    a, b, c = f"{slug}a", f"{slug}b", f"{slug}c"
    data = f"shared/data_{slug}.txt"
    data2 = f"shared/two_{slug}.txt"
    script = f"tool-{slug}"

    def init(name: str, version: str) -> dict[str, str]:
        return {f"{name}/__init__.py": f"VERSION = {version!r}\n"}

    def lock(*items: tuple[str, str]) -> tuple[tuple[str, str], ...]:
        return tuple(items)

    a1 = _spec(a, "1.0", {**init(a, "1.0"), data: f"{a}-{variant}\n"})
    b1_shared = _spec(b, "1.0", {**init(b, "1.0"), data: f"{b}-{variant}\n"})
    a2 = _spec(a, "2.0", init(a, "2.0"))
    b2 = _spec(b, "2.0", init(b, "2.0"))

    if template == "remove-data-owner":
        wheels = (a1, b1_shared)
        lock_a, lock_b = lock((a, "1.0"), (b, "1.0")), lock((b, "1.0"))
    elif template == "upgrade-drops-data":
        wheels = (a1, a2, b1_shared)
        lock_a, lock_b = lock((a, "1.0"), (b, "1.0")), lock((a, "2.0"), (b, "1.0"))
    elif template == "remove-console-script-owner":
        wheels = (
            _spec(a, "1.0", init(a, "1.0"), entry_points={script: f"{a}:main"}),
            _spec(b, "1.0", init(b, "1.0"), entry_points={script: f"{b}:main"}),
        )
        lock_a, lock_b = lock((a, "1.0"), (b, "1.0")), lock((b, "1.0"))
    elif template == "upgrade-drops-console-script":
        wheels = (
            _spec(a, "1.0", init(a, "1.0"), entry_points={script: f"{a}:main"}),
            a2,
            _spec(b, "1.0", init(b, "1.0"), entry_points={script: f"{b}:main"}),
        )
        lock_a, lock_b = lock((a, "1.0"), (b, "1.0")), lock((a, "2.0"), (b, "1.0"))
    elif template == "remove-data-script-owner":
        wheels = (
            _spec(
                a,
                "1.0",
                {**init(a, "1.0"), f"{a}-1.0.data/scripts/{script}": "#!/bin/sh\necho a\n"},
            ),
            _spec(
                b,
                "1.0",
                {**init(b, "1.0"), f"{b}-1.0.data/scripts/{script}": "#!/bin/sh\necho b\n"},
            ),
        )
        lock_a, lock_b = lock((a, "1.0"), (b, "1.0")), lock((b, "1.0"))
    elif template == "upgrade-drops-one-of-two-files":
        wheels = (
            _spec(
                a,
                "1.0",
                {
                    **init(a, "1.0"),
                    data: f"{a}-data-{variant}\n",
                    data2: f"{a}-two-{variant}\n",
                },
            ),
            _spec(a, "2.0", {**init(a, "2.0"), data2: f"{a}-two-new-{variant}\n"}),
            _spec(
                b,
                "1.0",
                {
                    **init(b, "1.0"),
                    data: f"{b}-data-{variant}\n",
                    data2: f"{b}-two-{variant}\n",
                },
            ),
        )
        lock_a, lock_b = lock((a, "1.0"), (b, "1.0")), lock((a, "2.0"), (b, "1.0"))
    elif template == "remove-data-and-script-owner":
        wheels = (
            _spec(
                a,
                "1.0",
                {**init(a, "1.0"), data: f"{a}-{variant}\n"},
                entry_points={script: f"{a}:main"},
            ),
            _spec(
                b,
                "1.0",
                {**init(b, "1.0"), data: f"{b}-{variant}\n"},
                entry_points={script: f"{b}:main"},
            ),
        )
        lock_a, lock_b = lock((a, "1.0"), (b, "1.0")), lock((b, "1.0"))
    elif template == "remove-data-owner-with-extras":
        wheels = (
            _spec(
                a,
                "1.0",
                {
                    **init(a, "1.0"),
                    data: f"{a}-{variant}\n",
                    f"{a}/extra.txt": "alpha-only\n",
                },
            ),
            _spec(
                b,
                "1.0",
                {
                    **init(b, "1.0"),
                    data: f"{b}-{variant}\n",
                    f"{b}/extra.txt": "beta-kept\n",
                },
            ),
        )
        lock_a, lock_b = lock((a, "1.0"), (b, "1.0")), lock((b, "1.0"))
    elif template == "remove-all-data-owners":
        wheels = (a1, b1_shared, a2, b2)
        lock_a, lock_b = lock((a, "1.0"), (b, "1.0")), lock((a, "2.0"), (b, "2.0"))
    elif template == "replace-shared-owners-with-new-package":
        wheels = (
            a1,
            b1_shared,
            a2,
            b2,
            _spec(c, "1.0", {**init(c, "1.0"), data: f"{c}-{variant}\n"}),
        )
        lock_a = lock((a, "1.0"), (b, "1.0"))
        lock_b = lock((a, "2.0"), (b, "2.0"), (c, "1.0"))
    else:  # pragma: no cover
        raise AssertionError(f"unhandled matrix template {template}")

    return Fixture(
        id=f"mx-{index:03d}-{template}",
        title=f"Matrix {template} variant {variant}",
        description="Collision-bearing transition matrix scenario.",
        tags=("matrix", template),
        lock_a=lock_a,
        lock_b=lock_b,
        wheels=wheels,
    )


def matrix_fixtures(scenarios: int = DEFAULT_MATRIX_SCENARIOS) -> list[Fixture]:
    if scenarios < 0:
        raise ValueError("scenarios must be non-negative")
    fixtures: list[Fixture] = []
    for index in range(scenarios):
        fixture = _matrix_fixture(index)
        if not collision_summary(fixture):
            raise AssertionError(
                f"{fixture.id}: matrix fixture is not collision-bearing"
            )
        fixtures.append(fixture)
    return fixtures


def _atomic_write(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _empty_state(scenarios: int, installers: Sequence[str], now: str) -> dict[str, Any]:
    return {
        "project": PROJECT_NAME,
        "version": __version__,
        "scenarios": scenarios,
        "installers": list(installers),
        "processed": 0,
        "complete": scenarios == 0,
        "started_at": now,
        "updated_at": now,
        "rows": [],
    }


def _load_state(path: Path) -> dict[str, Any]:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read matrix checkpoint {path}: {exc}") from exc
    if (
        not isinstance(state, dict)
        or "scenarios" not in state
        or not isinstance(state.get("rows"), list)
        or not isinstance(state.get("installers"), list)
        or not isinstance(state.get("processed"), int)
    ):
        raise ValueError(f"invalid matrix checkpoint structure: {path}")
    return state


def _compact_row(
    index: int, fixture: Fixture, installer: str, result: dict[str, Any]
) -> dict[str, Any]:
    template = next(
        (tag for tag in fixture.tags if tag in MATRIX_TEMPLATES),
        "unknown",
    )
    diff = result.get("diff")
    error = None
    if result.get("harness_errors"):
        error = "; ".join(
            f"{item.get('stage')}: {item.get('error')}" for item in result["harness_errors"]
        )
    return {
        "index": index,
        "fixture_id": fixture.id,
        "template": template,
        "installer": installer,
        "collision_bearing": bool(collision_summary(fixture)),
        "status": result["status"],
        "diff": compact_diff(diff) if diff else None,
        "diff_counts": dict(diff["counts"]) if diff else None,
        "commands_returncodes": [item["returncode"] for item in result.get("commands", [])],
        "harness_error": error,
        "duration_s": result.get("duration_s"),
    }


def _matrix_summary(
    fixtures: Sequence[Fixture],
    installers: Sequence[str],
    rows: Sequence[dict[str, Any]],
    completed: int,
) -> dict[str, Any]:
    total_expected = len(fixtures) * len(installers)
    by_status = Counter(row["status"] for row in rows)
    by_installer: dict[str, Counter[str]] = {
        name: Counter() for name in installers
    }
    by_template: dict[str, Counter[str]] = {}
    for row in rows:
        by_installer[row["installer"]][row["status"]] += 1
        by_template.setdefault(row["template"], Counter())[row["status"]] += 1
    collision_scenarios = sum(1 for fixture in fixtures if collision_summary(fixture))
    collision_transitions = sum(1 for row in rows if row["collision_bearing"])
    failures = by_status.get("transition_failure", 0)
    harness_errors = by_status.get("harness_error", 0)
    equivalent = by_status.get("equivalent", 0)
    evaluated = completed >= 100 and collision_transitions >= 100
    all_equivalent = failures == 0 and harness_errors == 0
    triggered = bool(evaluated and all_equivalent)
    kill = {
        "description": (
            "Current installers preserve equivalence across 100 collision-bearing transitions"
        ),
        "required_collision_bearing_transitions": 100,
        "completed_transitions": completed,
        "collision_bearing_transitions_completed": collision_transitions,
        "evaluated": evaluated,
        "all_equivalent": all_equivalent,
        "triggered": triggered,
        "note": (
            "Not triggered: one or more transition failures were observed."
            if evaluated and not all_equivalent
            else (
                "Triggered: installers preserved equivalence across >=100 collision-bearing transitions."
                if triggered
                else "Not yet evaluated: fewer than 100 collision-bearing transitions completed."
            )
        ),
    }
    return {
        "scenarios": len(fixtures),
        "installers": list(installers),
        "expected_transitions": total_expected,
        "completed_transitions": completed,
        "all_scenarios_collision_bearing": collision_scenarios == len(fixtures),
        "collision_bearing_scenarios": collision_scenarios,
        "collision_bearing_transitions": collision_transitions,
        "equivalent_transitions": equivalent,
        "transition_failures": failures,
        "harness_errors": harness_errors,
        "by_status": {
            key: int(by_status.get(key, 0))
            for key in ("equivalent", "transition_failure", "harness_error")
        },
        "by_installer": {
            name: {
                key: int(by_installer[name].get(key, 0))
                for key in ("equivalent", "transition_failure", "harness_error")
            }
            for name in installers
        },
        "by_template": {
            template: {
                key: int(by_template[template].get(key, 0))
                for key in ("equivalent", "transition_failure", "harness_error")
            }
            for template in sorted(by_template)
        },
        "kill_criterion": kill,
    }


def run_matrix(
    *,
    scenarios: int = DEFAULT_MATRIX_SCENARIOS,
    installers: Sequence[str] = INSTALLERS,
    runtime_dir: Path | str = ".runtime",
    real_wheelhouse_path: Path | str | None = None,
    checkpoint: Path | str | None = None,
    fresh: bool = False,
    max_new: int | None = None,
    progress: Callable[[str], None] | None = None,
    runner: SuiteRunner | None = None,
) -> dict[str, Any]:
    """Run a resumable collision-bearing transition matrix."""

    if scenarios < 0:
        raise ValueError("scenarios must be non-negative")
    if max_new is not None and max_new < 0:
        raise ValueError("max_new must be non-negative")
    installers = tuple(installers)
    fixtures = matrix_fixtures(scenarios)
    transitions_total = len(fixtures) * len(installers)
    checkpoint_path = Path(checkpoint) if checkpoint is not None else None
    now = _now_iso()
    if checkpoint_path is not None and checkpoint_path.exists() and not fresh:
        state = _load_state(checkpoint_path)
        if int(state.get("scenarios", -1)) != scenarios or list(
            state.get("installers", [])
        ) != list(installers):
            raise ValueError(
                "matrix checkpoint configuration does not match requested scenarios/installers; "
                "use --fresh to start over"
            )
        processed = int(state.get("processed", 0))
        if processed > transitions_total:
            raise ValueError(
                f"checkpoint processed {processed} transitions > requested {transitions_total}"
            )
        state["complete"] = processed >= transitions_total
    else:
        state = _empty_state(scenarios, installers, now)
        if checkpoint_path is not None:
            _atomic_write(checkpoint_path, state)

    own_runner = runner is None
    if runner is None:
        runner = SuiteRunner(
            runtime_dir=runtime_dir,
            real_wheelhouse_path=real_wheelhouse_path,
            installers=installers,
        )
    try:
        processed = int(state["processed"])
        remaining = max(0, transitions_total - processed)
        to_run = remaining if max_new is None else min(remaining, max_new)
        if progress:
            progress(
                f"matrix scenarios={scenarios} installers={list(installers)} "
                f"processed={processed} remaining={remaining} running={to_run}"
            )
        for offset in range(to_run):
            index = processed + offset
            fixture = fixtures[index // len(installers)]
            installer = installers[index % len(installers)]
            if progress:
                progress(
                    f"[{index + 1}/{transitions_total}] {fixture.id} [{installer}] ..."
                )
            result = runner.evaluate_transition(fixture, installer)
            row = _compact_row(index, fixture, installer, result)
            state["rows"].append(row)
            state["processed"] = index + 1
            state["updated_at"] = _now_iso()
            state["complete"] = int(state["processed"]) >= transitions_total
            if checkpoint_path is not None:
                _atomic_write(checkpoint_path, state)
            if progress:
                progress(
                    f"[{index + 1}/{transitions_total}] {fixture.id} [{installer}]: "
                    f"{result['status']}"
                )
        rows = list(state["rows"])
        processed_after = int(state["processed"])
        completed = len(rows)
        summary = _matrix_summary(fixtures, installers, rows, completed)
        environment = runner.environment()
        criteria = {
            "at_least_100_collision_bearing_transitions_completed": (
                completed >= 100 and summary["collision_bearing_transitions"] >= 100
            ),
            "all_scenarios_collision_bearing": bool(
                summary["all_scenarios_collision_bearing"]
            ),
            "all_installers_exercised": all(
                sum(summary["by_installer"][name].values()) > 0 for name in installers
            ),
            "no_harness_errors": summary["harness_errors"] == 0,
            "transition_failures_found": summary["transition_failures"] > 0,
            "kill_criterion_triggered": bool(summary["kill_criterion"]["triggered"]),
        }
        criteria["health_ok"] = bool(
            criteria["all_scenarios_collision_bearing"]
            and criteria["all_installers_exercised"]
            and criteria["no_harness_errors"]
        )
        criteria["success"] = bool(
            criteria["at_least_100_collision_bearing_transitions_completed"]
            and criteria["all_scenarios_collision_bearing"]
            and criteria["all_installers_exercised"]
            and criteria["no_harness_errors"]
            and criteria["transition_failures_found"]
        )
        return {
            "generated_at": _now_iso(),
            "project": PROJECT_NAME,
            "version": __version__,
            "environment": environment,
            "settings": {
                "scenarios": scenarios,
                "installers": list(installers),
                "templates": list(MATRIX_TEMPLATES),
                "deterministic": True,
            },
            "summary": summary,
            "criteria": criteria,
            "started_at": state.get("started_at"),
            "updated_at": state.get("updated_at"),
            "completed": processed_after >= transitions_total,
            "rows": rows,
            "status_definitions": STATUS_DESCRIPTIONS,
        }
    finally:
        if own_runner:
            runner.close()
