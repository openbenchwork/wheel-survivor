#!/usr/bin/env python3
"""Recompute the Wheel Survivor retro-gate from checked-in evidence."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import tempfile
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

from wheel_survivor import __version__, cli
from wheel_survivor.fixtures import Fixture, collision_summary, curated_fixtures
from wheel_survivor.kinds import failure_kinds
from wheel_survivor.matrix import MATRIX_TEMPLATES, matrix_fixtures
from wheel_survivor.versions import PIP_VERSION, PROJECT_NAME, UV_VERSION

PROJECT_ROOT = Path(__file__).resolve().parents[1]

SCHEMA_VERSION = 1
EXPECTED_UV = "0.11.32"
EXPECTED_PIP = "26.3.1"
MIN_FAILURE_KINDS = 3
MAX_MINIMAL_WHEELS = 4
MIN_COLLISION_TRANSITIONS = 100
EXPECTED_CURATED_FIXTURES = 14
EXPECTED_SYNTHETIC_FIXTURES = 11
EXPECTED_REAL_FIXTURES = 3
EXPECTED_CURATED_TRANSITIONS = 28
EXPECTED_FAILURE_PAIRS = 12
EXPECTED_CLEAN_FIXTURES = 7
EXPECTED_SCENARIOS = 60
EXPECTED_MATRIX_TRANSITIONS = 120

EVIDENCE_FILES = (
    "GATE.md",
    "reports/corpus.json",
    "reports/results.json",
    "reports/failure-kinds.json",
    "reports/matrix.json",
    "reports/summary.csv",
    "reports/summary.md",
    "src/wheel_survivor/fixtures.py",
    "src/wheel_survivor/kinds.py",
    "src/wheel_survivor/matrix.py",
    "src/wheel_survivor/versions.py",
)

COUNT_KEYS = (
    "only_fresh",
    "only_incremental",
    "changed",
    "links_only_fresh",
    "links_only_incremental",
    "links_changed",
    "dirs_only_fresh",
    "dirs_only_incremental",
)

STATUSES = ("equivalent", "transition_failure", "harness_error")
INSTALLERS = ("uv", "pip")

CRITERIA_META: tuple[tuple[str, str, dict[str, Any]], ...] = (
    (
        "S1_distinct_failure_kinds",
        (
            "At least three distinct reproducible transition failures verified "
            "from fresh-vs-incremental diffs, with every declared failure kind "
            "verified by its representative path-suffix checks."
        ),
        {
            "min_verified_kinds": MIN_FAILURE_KINDS,
            "all_declared_kinds_verified": True,
            "declared_kinds": 4,
        },
    ),
    (
        "S2_minimized_materializable_fixtures",
        (
            "Every verified failure kind has a non-real failure-tagged "
            "representative fixture with 1-4 synthetic wheels that materializes "
            "offline twice to byte-identical wheels, locks, and README."
        ),
        {
            "min_verified_kinds": MIN_FAILURE_KINDS,
            "coverage": "all_verified_kinds",
            "max_wheels": MAX_MINIMAL_WHEELS,
            "deterministic_runs": 2,
        },
    ),
    (
        "S3_curated_suite_integrity",
        (
            "Curated suite complete and consistent on both pinned real "
            "installers: all fixtures/transitions executed, clean controls "
            "equivalent, all expected failures observed with no unexpected "
            "failures or harness errors, all commands exit 0, and checked-in "
            "aggregates match recomputation."
        ),
        {
            "fixtures": EXPECTED_CURATED_FIXTURES,
            "synthetic_fixtures": EXPECTED_SYNTHETIC_FIXTURES,
            "real_fixtures": EXPECTED_REAL_FIXTURES,
            "transitions": EXPECTED_CURATED_TRANSITIONS,
            "clean_fixtures": EXPECTED_CLEAN_FIXTURES,
            "expected_failure_pairs": EXPECTED_FAILURE_PAIRS,
            "harness_errors": 0,
            "missing_expected_failures": 0,
            "unexpected_failures": 0,
            "non_zero_commands": 0,
            "pinned_installers": {"uv": EXPECTED_UV, "pip": EXPECTED_PIP},
        },
    ),
    (
        "S4_collision_matrix_health",
        (
            "Complete deterministic collision-bearing matrix: all configured "
            "scenarios collision-bearing, every row matches generated fixture "
            "definitions, health checks pass, and real transition failures exist."
        ),
        {
            "scenarios": EXPECTED_SCENARIOS,
            "transitions": EXPECTED_MATRIX_TRANSITIONS,
            "min_collision_bearing_transitions_completed": MIN_COLLISION_TRANSITIONS,
            "all_scenarios_collision_bearing": True,
            "both_installers_exercised": True,
            "harness_errors": 0,
            "non_zero_commands": 0,
            "min_transition_failures": 1,
        },
    ),
)

KILL_META: tuple[tuple[str, str], ...] = (
    (
        "K1_preserve_equivalence_100_collision_transitions",
        "Current installers preserve equivalence across 100 collision-bearing transitions",
    ),
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect_evidence_hashes(root: Path) -> tuple[dict[str, str | None], list[str]]:
    hashes: dict[str, str | None] = {}
    missing: list[str] = []
    for rel in EVIDENCE_FILES:
        path = root / rel
        try:
            if path.is_file():
                hashes[rel] = sha256_file(path)
            else:
                hashes[rel] = None
                missing.append(rel)
        except OSError:
            hashes[rel] = None
            missing.append(rel)
    return hashes, missing


def _load_json(
    path: Path, label: str, errors: list[str]
) -> dict[str, Any] | None:
    if not path.is_file():
        errors.append(f"missing {label}")
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        errors.append(f"cannot parse {label}: {exc}")
        return None
    if not isinstance(value, dict):
        errors.append(f"{label}: top-level JSON must be an object")
        return None
    return value


def _diff_paths(diff: dict[str, Any], key: str) -> list[str]:
    items = diff.get(key)
    if not isinstance(items, list):
        return []
    paths: list[str] = []
    for item in items:
        if isinstance(item, dict) and isinstance(item.get("path"), str):
            paths.append(item["path"])
        elif isinstance(item, str):
            paths.append(item)
    return paths


def _validate_diff(
    diff: Any, status: str, label: str, errors: list[str]
) -> bool:
    if not isinstance(diff, dict):
        errors.append(f"{label}: missing or invalid diff")
        return False
    ok = True
    counts = diff.get("counts")
    if not isinstance(counts, dict):
        errors.append(f"{label}: missing diff counts")
        return False
    for key in COUNT_KEYS:
        value = counts.get(key)
        if type(value) is not int or value < 0:
            errors.append(f"{label}: invalid count {key}={value!r}")
            ok = False
    if not ok:
        return False
    total = sum(counts[key] for key in COUNT_KEYS)
    is_equiv = diff.get("is_equivalent")
    if not isinstance(is_equiv, bool):
        errors.append(f"{label}: non-bool is_equivalent")
        ok = False
    elif is_equiv != (total == 0):
        errors.append(f"{label}: is_equivalent inconsistent with diff counts")
        ok = False
    for key in COUNT_KEYS:
        items = diff.get(key)
        if items is None:
            continue
        if not isinstance(items, list):
            errors.append(f"{label}: {key} is not a list")
            ok = False
        elif len(items) != counts[key]:
            errors.append(
                f"{label}: {key} length {len(items)} != count {counts[key]}"
            )
            ok = False
    if status == "equivalent" and (not is_equiv or total != 0):
        errors.append(f"{label}: equivalent status requires zero diff")
        ok = False
    if status == "transition_failure" and (is_equiv is True or total == 0):
        errors.append(f"{label}: transition_failure status requires non-empty diff")
        ok = False
    return ok


def _commands_ok(commands: Any) -> tuple[bool, int]:
    if not isinstance(commands, list) or not commands:
        return False, 1
    bad = 0
    for command in commands:
        if not isinstance(command, dict):
            bad += 1
            continue
        returncode = command.get("returncode")
        if type(returncode) is not int or returncode != 0:
            bad += 1
    return bad == 0, bad


def _tree_hashes(root: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            hashes[path.relative_to(root).as_posix()] = sha256_file(path)
    return hashes


def _materialize_check(fixture: Fixture) -> dict[str, Any]:
    details: dict[str, Any] = {
        "fixture_id": fixture.id,
        "wheels": len(fixture.wheels),
        "synthetic": not fixture.is_real,
        "failure_tag": "failure" in fixture.tags,
        "deterministic": False,
        "valid": False,
        "error": None,
    }
    if (
        fixture.is_real
        or "failure" not in fixture.tags
        or not fixture.wheels
        or len(fixture.wheels) > MAX_MINIMAL_WHEELS
    ):
        details["error"] = "not a minimal synthetic failure fixture"
        return details
    try:
        with tempfile.TemporaryDirectory(prefix="ws-gate-") as tmp:
            targets: list[Path] = []
            for index in range(2):
                target = Path(tmp) / f"run{index}"
                captured = io.StringIO()
                with redirect_stdout(captured), redirect_stderr(captured):
                    returncode = cli.main(
                        [
                            "materialize",
                            fixture.id,
                            "--output-dir",
                            str(target),
                        ]
                    )
                if returncode != 0:
                    raise RuntimeError(
                        f"materialize exited {returncode}: {captured.getvalue().strip()}"
                    )
                targets.append(target)
            trees = [_tree_hashes(target) for target in targets]
            target = targets[0]
            wheel_names = sorted(
                path.name for path in (target / "wheels").glob("*.whl")
            )
            expected_wheels = sorted(spec.filename for spec in fixture.wheels)
            expected_a = "".join(
                f"{name}=={version}\n" for name, version in fixture.lock_a
            )
            expected_b = "".join(
                f"{name}=={version}\n" for name, version in fixture.lock_b
            )
            lock_a = (target / "lockA.txt").read_text(encoding="utf-8")
            lock_b = (target / "lockB.txt").read_text(encoding="utf-8")
            readme = (target / "README.md").read_text(encoding="utf-8")
            expected_files = {
                "README.md",
                "lockA.txt",
                "lockB.txt",
                *(f"wheels/{name}" for name in expected_wheels),
            }
            valid = bool(
                wheel_names == expected_wheels
                and lock_a == expected_a
                and lock_b == expected_b
                and "uv pip sync" in readme
                and "pip install" in readme
                and fixture.id in readme
                and set(trees[0]) == expected_files
            )
            details["deterministic"] = trees[0] == trees[1]
            details["valid"] = valid
            if not valid:
                details["error"] = "materialized tree does not match fixture"
    except Exception as exc:  # fail closed on any materialization issue
        details["error"] = f"{type(exc).__name__}: {exc}"
    return details


def _recompute_kinds(
    transitions: list[Any],
    fixture_map: dict[str, Fixture],
    kinds: list[Any],
    errors: list[str],
) -> list[dict[str, Any]]:
    transition_map: dict[tuple[Any, Any], dict[str, Any]] = {}
    for transition in transitions:
        if not isinstance(transition, dict):
            continue
        key = (transition.get("fixture_id"), transition.get("installer"))
        transition_map[key] = transition

    observations: dict[str, list[dict[str, Any]]] = {
        kind.id: [] for kind in kinds
    }
    for transition in transitions:
        if not isinstance(transition, dict):
            continue
        fixture = fixture_map.get(transition.get("fixture_id"))
        installer = transition.get("installer")
        if fixture is None or installer not in INSTALLERS:
            continue
        expected = fixture.expected_failure_for(installer)
        if (
            expected in observations
            and transition.get("status") == "transition_failure"
        ):
            diff = transition.get("diff")
            diff_counts = diff.get("counts") if isinstance(diff, dict) else None
            observations[expected].append(
                {
                    "fixture_id": fixture.id,
                    "installer": installer,
                    "diff_counts": diff_counts,
                }
            )

    results: list[dict[str, Any]] = []
    for kind in kinds:
        representative = transition_map.get(
            (kind.representative_fixture, kind.representative_installer)
        )
        fixture = fixture_map.get(kind.representative_fixture)
        status = (
            representative.get("status") if isinstance(representative, dict) else None
        )
        fresh_ok = False
        incremental_ok = False
        if (
            isinstance(representative, dict)
            and status == "transition_failure"
            and isinstance(representative.get("diff"), dict)
        ):
            diff = representative["diff"]
            fresh_paths = _diff_paths(diff, "only_fresh")
            incremental_paths = _diff_paths(diff, "only_incremental")
            fresh_ok = all(
                any(path.endswith(suffix) for path in fresh_paths)
                for suffix in kind.expected_only_fresh_suffixes
            )
            incremental_ok = all(
                any(path.endswith(suffix) for path in incremental_paths)
                for suffix in kind.expected_only_incremental_suffixes
            )
        expected_kind_ok = bool(
            fixture is not None
            and fixture.expected_failure_for(kind.representative_installer) == kind.id
        )
        observed = observations.get(kind.id, [])
        verified = bool(
            isinstance(representative, dict)
            and status == "transition_failure"
            and fresh_ok
            and incremental_ok
            and observed
            and expected_kind_ok
        )
        if fixture is None:
            errors.append(
                f"failure kind {kind.id}: unknown representative fixture "
                f"{kind.representative_fixture}"
            )
        results.append(
            {
                "id": kind.id,
                "representative_fixture": kind.representative_fixture,
                "representative_installer": kind.representative_installer,
                "expected_kind_ok": expected_kind_ok,
                "status": status,
                "expected_only_fresh_ok": fresh_ok,
                "expected_only_incremental_ok": incremental_ok,
                "observed_transitions": len(observed),
                "verified": verified,
            }
        )
    return results


def _recompute_curated(
    results: dict[str, Any] | None,
    fixtures: list[Fixture],
    kinds: list[Any],
    validation_errors: list[str],
) -> dict[str, Any]:
    fixture_map = {fixture.id: fixture for fixture in fixtures}
    installers = list(INSTALLERS)
    transitions_raw = results.get("transitions") if isinstance(results, dict) else None
    transitions: list[Any] = (
        transitions_raw if isinstance(transitions_raw, list) else []
    )
    if results is not None and not isinstance(transitions_raw, list):
        validation_errors.append("results.transitions is not a list")
    rows_valid = results is not None and isinstance(transitions_raw, list)
    seen_pairs: set[tuple[Any, Any]] = set()
    environment = results.get("environment") if isinstance(results, dict) else {}
    environment = environment if isinstance(environment, dict) else {}
    settings = results.get("settings") if isinstance(results, dict) else {}
    settings = settings if isinstance(settings, dict) else {}
    if results is not None:
        if settings.get("installers") != installers:
            validation_errors.append(
                "results.settings.installers does not equal ['uv', 'pip']"
            )
            rows_valid = False
        if settings.get("real_mode") != "all":
            validation_errors.append(
                "results.settings.real_mode is not 'all' (full 14-fixture snapshot required)"
            )
            rows_valid = False
    uv_env = environment.get("uv") if isinstance(environment.get("uv"), dict) else {}
    pip_env = environment.get("pip") if isinstance(environment.get("pip"), dict) else {}
    installers_available = bool(
        uv_env.get("available") is True and pip_env.get("available") is True
    )
    pinned_versions_ok = bool(
        UV_VERSION == EXPECTED_UV
        and PIP_VERSION == EXPECTED_PIP
        and uv_env.get("detected") == EXPECTED_UV
        and pip_env.get("detected") == EXPECTED_PIP
        and uv_env.get("pinned") == EXPECTED_UV
        and pip_env.get("pinned") == EXPECTED_PIP
    )

    by_status: Counter[str] = Counter()
    by_installer: dict[str, Counter[str]] = {
        name: Counter() for name in installers
    }
    harness_error_events = 0
    harness_error_transitions = 0
    command_errors = 0
    transitions_valid = bool(rows_valid and results is not None)
    transitions_obs: list[dict[str, Any]] = []

    for index, transition in enumerate(transitions):
        if not isinstance(transition, dict):
            validation_errors.append(f"results.transitions[{index}] is not an object")
            transitions_valid = False
            continue
        fixture_id = transition.get("fixture_id")
        installer = transition.get("installer")
        fixture = fixture_map.get(fixture_id)
        label = f"results.transitions[{index}] ({fixture_id}/{installer})"
        if fixture is None:
            validation_errors.append(f"{label}: unknown fixture")
            transitions_valid = False
        if installer not in installers:
            validation_errors.append(f"{label}: unknown installer")
            transitions_valid = False
        pair = (fixture_id, installer)
        if pair in seen_pairs:
            validation_errors.append(f"{label}: duplicate fixture/installer pair")
            transitions_valid = False
        seen_pairs.add(pair)
        status = transition.get("status")
        if status not in STATUSES:
            validation_errors.append(f"{label}: invalid status {status!r}")
            transitions_valid = False
            continue
        by_status[status] += 1
        if installer in by_installer:
            by_installer[installer][status] += 1
        else:
            transitions_valid = False

        if fixture is not None and installer in installers:
            expected_kind = fixture.expected_failure_for(installer)
            if transition.get("expected_failure_kind") != expected_kind:
                validation_errors.append(
                    f"{label}: expected_failure_kind does not match fixture definition"
                )
                transitions_valid = False

        raw_harness_errors = transition.get("harness_errors")
        if raw_harness_errors is not None and not isinstance(raw_harness_errors, list):
            validation_errors.append(f"{label}: harness_errors is not a list")
            transitions_valid = False
            raw_harness_errors = []
        raw_harness_errors = raw_harness_errors or []
        harness_error_events += len(raw_harness_errors)
        if status == "harness_error" or raw_harness_errors:
            harness_error_transitions += 1
        if status == "harness_error" and not raw_harness_errors:
            validation_errors.append(
                f"{label}: harness_error status without harness_errors entries"
            )
            transitions_valid = False
        if raw_harness_errors and status != "harness_error":
            validation_errors.append(
                f"{label}: harness_errors present with status {status}"
            )
            transitions_valid = False

        ok_commands, bad_commands = _commands_ok(transition.get("commands"))
        if not ok_commands:
            command_errors += bad_commands
            validation_errors.append(f"{label}: non-zero or missing command return code")
            transitions_valid = False

        if status in ("equivalent", "transition_failure"):
            if not _validate_diff(
                transition.get("diff"), status, label, validation_errors
            ):
                transitions_valid = False

        pinned = EXPECTED_UV if installer == "uv" else EXPECTED_PIP
        if installer in installers or installer in INSTALLERS:
            if (
                transition.get("installer_detected_version") != pinned
                or transition.get("installer_pinned_version") != pinned
            ):
                pinned_versions_ok = False
                validation_errors.append(f"{label}: installer version not pinned {pinned}")
        transitions_obs.append(transition)

    expected_pairs = {
        (fixture.id, installer)
        for fixture in fixtures
        for installer in installers
    }
    missing_pairs = sorted(expected_pairs - seen_pairs)
    extra_pairs = sorted(seen_pairs - expected_pairs)
    if results is not None and (missing_pairs or extra_pairs):
        validation_errors.append(
            f"results transitions pair set mismatch: missing={missing_pairs}, extra={extra_pairs}"
        )
        transitions_valid = False

    kind_results = _recompute_kinds(transitions_obs, fixture_map, kinds, validation_errors)
    kind_ids = {kind.id for kind in kinds}
    expected_total = 0
    expected_observed = 0
    missing_expected = 0
    unexpected_failures = 0
    undeclared_kinds = 0
    clean_ids = {fixture.id for fixture in fixtures if not fixture.expected_failures}
    clean_pairs = {
        (fixture.id, installer)
        for fixture in fixtures
        if fixture.id in clean_ids
        for installer in installers
    }
    pair_status: dict[tuple[Any, Any], Any] = {}
    for transition in transitions_obs:
        if not isinstance(transition, dict):
            continue
        fixture = fixture_map.get(transition.get("fixture_id"))
        installer = transition.get("installer")
        if fixture is None or installer not in installers:
            continue
        pair_status[(fixture.id, installer)] = transition.get("status")
        expected_kind = fixture.expected_failure_for(installer)
        if expected_kind is not None:
            expected_total += 1
            if expected_kind not in kind_ids:
                undeclared_kinds += 1
            if transition.get("status") == "transition_failure":
                expected_observed += 1
            else:
                missing_expected += 1
        elif transition.get("status") == "transition_failure":
            unexpected_failures += 1
    # Count missing expected pairs not present as rows at all.
    for fixture in fixtures:
        for installer in installers:
            if fixture.expected_failure_for(installer) is not None and (
                fixture.id,
                installer,
            ) not in pair_status:
                expected_total += 1
                missing_expected += 1

    clean_transitions = sum(
        1 for pair in clean_pairs if pair in pair_status
    )
    clean_equivalent = bool(clean_pairs) and all(
        pair_status.get(pair) == "equivalent" for pair in clean_pairs
    )
    fixture_count = len(fixtures)
    synthetic_count = sum(1 for fixture in fixtures if not fixture.is_real)
    real_count = sum(1 for fixture in fixtures if fixture.is_real)
    verified_ids = [entry["id"] for entry in kind_results if entry["verified"]]
    transitions_count = len(transitions)

    obs = {
        "available": results is not None,
        "fixtures": fixture_count,
        "synthetic_fixtures": synthetic_count,
        "real_fixtures": real_count,
        "installers": installers,
        "expected_transitions": fixture_count * len(installers),
        "transitions": transitions_count,
        "equivalent_transitions": int(by_status.get("equivalent", 0)),
        "transition_failures": int(by_status.get("transition_failure", 0)),
        "harness_errors": harness_error_events,
        "harness_error_transitions": harness_error_transitions,
        "command_errors": command_errors,
        "by_status": {
            key: int(by_status.get(key, 0)) for key in STATUSES
        },
        "by_installer": {
            name: {key: int(by_installer[name].get(key, 0)) for key in STATUSES}
            for name in installers
        },
        "clean_fixtures": len(clean_ids),
        "clean_transitions": clean_transitions,
        "clean_fixtures_equivalent": clean_equivalent,
        "failure_fixtures": sum(
            1 for fixture in fixtures if fixture.expected_failures
        ),
        "expected_failure_pairs_total": expected_total,
        "expected_failure_pairs_observed": expected_observed,
        "missing_expected_failures": missing_expected,
        "unexpected_failures": unexpected_failures,
        "undeclared_expected_kinds": undeclared_kinds,
        "failure_kinds_declared": len(kinds),
        "failure_kinds_verified": len(verified_ids),
        "failure_kind_ids": verified_ids,
        "kind_results": kind_results,
        "observed_failure_kind_transitions": sum(
            entry["observed_transitions"] for entry in kind_results
        ),
        "installers_available": installers_available,
        "pinned_versions_ok": pinned_versions_ok,
        "all_installers_exercised": all(
            sum(by_installer[name].values()) > 0 for name in installers
        ),
        "all_fixtures_executed": bool(
            transitions_count == fixture_count * len(installers)
            and not missing_pairs
            and not extra_pairs
        ),
        "rows_valid": transitions_valid,
        "missing_pairs": missing_pairs,
        "extra_pairs": extra_pairs,
    }
    return obs


def _recompute_matrix(
    matrix: dict[str, Any] | None,
    errors: list[str],
    validation_errors: list[str],
) -> dict[str, Any]:
    default = {
        "available": False,
        "rows_valid": False,
        "scenarios": 0,
        "installers": list(INSTALLERS),
        "expected_transitions": 0,
        "completed_transitions": 0,
        "all_scenarios_collision_bearing": False,
        "collision_bearing_scenarios": 0,
        "collision_bearing_transitions": 0,
        "equivalent_transitions": 0,
        "transition_failures": 0,
        "harness_errors": 0,
        "command_errors": 0,
        "by_status": {key: 0 for key in STATUSES},
        "by_installer": {
            name: {key: 0 for key in STATUSES} for name in INSTALLERS
        },
        "by_template": {},
        "kill_criterion": {
            "description": KILL_META[0][1],
            "required_collision_bearing_transitions": MIN_COLLISION_TRANSITIONS,
            "completed_transitions": 0,
            "collision_bearing_transitions_completed": 0,
            "evaluated": False,
            "all_equivalent": False,
            "triggered": False,
            "note": "Not yet evaluated: fewer than 100 collision-bearing transitions completed.",
        },
        "completed": False,
    }
    if matrix is None:
        return default

    settings = matrix.get("settings")
    settings = settings if isinstance(settings, dict) else {}
    scenarios = settings.get("scenarios")
    matrix_installers = settings.get("installers")
    rows_valid = True
    if type(scenarios) is not int or not (0 <= scenarios <= 1000):
        validation_errors.append("matrix.settings.scenarios is invalid")
        return {**default, "available": True, "rows_valid": False}
    if (
        not isinstance(matrix_installers, list)
        or len(matrix_installers) != 2
        or set(matrix_installers) != {"uv", "pip"}
        or len(set(matrix_installers)) != 2
    ):
        validation_errors.append("matrix.settings.installers must be ['uv', 'pip']")
        return {**default, "available": True, "rows_valid": False}
    installers = list(matrix_installers)
    try:
        expected_fixtures = matrix_fixtures(scenarios)
    except Exception as exc:
        validation_errors.append(f"matrix fixture generation failed: {exc}")
        return {**default, "available": True, "rows_valid": False}

    expected_rows: list[tuple[int, str, str, str, bool]] = []
    for index in range(len(expected_fixtures) * len(installers)):
        fixture = expected_fixtures[index // len(installers)]
        installer = installers[index % len(installers)]
        template = next(
            (tag for tag in fixture.tags if tag in MATRIX_TEMPLATES), "unknown"
        )
        expected_rows.append(
            (
                index,
                fixture.id,
                template,
                installer,
                bool(collision_summary(fixture)),
            )
        )

    rows_raw = matrix.get("rows")
    rows: list[Any] = rows_raw if isinstance(rows_raw, list) else []
    if not isinstance(rows_raw, list):
        validation_errors.append("matrix.rows is not a list")
        rows_valid = False
    if len(rows) != len(expected_rows):
        validation_errors.append(
            f"matrix rows count {len(rows)} != expected {len(expected_rows)}"
        )
        rows_valid = False

    seen_indexes: set[int] = set()
    by_status: Counter[str] = Counter()
    by_installer: dict[str, Counter[str]] = {
        name: Counter() for name in installers
    }
    by_template: dict[str, Counter[str]] = {}
    command_errors = 0
    harness_errors = 0
    collision_bearing_transitions = 0

    for row_index, row in enumerate(rows):
        if not isinstance(row, dict):
            validation_errors.append(f"matrix.rows[{row_index}] is not an object")
            rows_valid = False
            continue
        label = f"matrix.rows[{row_index}]"
        index = row.get("index")
        expected: tuple[int, str, str, str, bool] | None = None
        if type(index) is not int or not (0 <= index < len(expected_rows)):
            validation_errors.append(f"{label}: invalid index {index!r}")
            rows_valid = False
        elif index in seen_indexes:
            validation_errors.append(f"{label}: duplicate index {index}")
            rows_valid = False
        else:
            seen_indexes.add(index)
            expected = expected_rows[index]
            if (
                row.get("fixture_id") != expected[1]
                or row.get("template") != expected[2]
                or row.get("installer") != expected[3]
                or row.get("collision_bearing") is not expected[4]
            ):
                validation_errors.append(
                    f"{label}: row metadata does not match generated matrix fixture"
                )
                rows_valid = False
            if expected[4]:
                collision_bearing_transitions += 1
        status = row.get("status")
        if status not in STATUSES:
            validation_errors.append(f"{label}: invalid status {status!r}")
            rows_valid = False
            continue
        by_status[status] += 1
        expected_installer = expected[3] if expected is not None else row.get("installer")
        expected_template = expected[2] if expected is not None else row.get("template")
        if expected_installer in by_installer:
            by_installer[expected_installer][status] += 1
        if isinstance(expected_template, str):
            by_template.setdefault(expected_template, Counter())[status] += 1

        if status in ("equivalent", "transition_failure"):
            if not _validate_diff(row.get("diff"), status, label, validation_errors):
                rows_valid = False
            diff = row.get("diff")
            if isinstance(diff, dict) and row.get("diff_counts") != diff.get("counts"):
                validation_errors.append(f"{label}: diff_counts does not match diff counts")
                rows_valid = False
        if status == "harness_error":
            harness_errors += 1
            if not isinstance(row.get("harness_error"), str) or not row.get(
                "harness_error"
            ):
                validation_errors.append(f"{label}: harness_error status without message")
                rows_valid = False
        elif row.get("harness_error") is not None:
            validation_errors.append(f"{label}: harness_error message on non-error status")
            rows_valid = False

        returncodes = row.get("commands_returncodes")
        if (
            not isinstance(returncodes, list)
            or not returncodes
            or any(type(code) is not int or code != 0 for code in returncodes)
        ):
            command_errors += 1
            validation_errors.append(f"{label}: non-zero or missing command return codes")
            rows_valid = False

    missing_indexes = sorted(set(range(len(expected_rows))) - seen_indexes)
    if missing_indexes:
        validation_errors.append(f"matrix missing row indexes: {missing_indexes[:10]}")
        rows_valid = False

    completed_transitions = len(rows)
    equivalent = int(by_status.get("equivalent", 0))
    failures = int(by_status.get("transition_failure", 0))
    collision_scenarios = sum(
        1 for fixture in expected_fixtures if collision_summary(fixture)
    )
    all_scenarios_collision_bearing = bool(expected_fixtures) and (
        collision_scenarios == len(expected_fixtures)
    )
    expected_transitions = len(expected_rows)
    completed = bool(
        len(rows) == expected_transitions
        and matrix.get("completed") is True
    )
    if matrix.get("completed") is not True:
        validation_errors.append("matrix.completed is not true")
        rows_valid = False
    evaluated = bool(
        completed_transitions >= 100
        and collision_bearing_transitions >= MIN_COLLISION_TRANSITIONS
    )
    all_equivalent = failures == 0 and harness_errors == 0
    triggered = bool(evaluated and all_equivalent)
    if evaluated and not all_equivalent:
        note = "Not triggered: one or more transition failures were observed."
    elif triggered:
        note = (
            "Triggered: installers preserved equivalence across >=100 "
            "collision-bearing transitions."
        )
    else:
        note = (
            "Not yet evaluated: fewer than 100 collision-bearing transitions completed."
        )
    obs = {
        "available": True,
        "rows_valid": rows_valid,
        "scenarios": len(expected_fixtures),
        "installers": installers,
        "expected_transitions": expected_transitions,
        "completed_transitions": completed_transitions,
        "all_scenarios_collision_bearing": all_scenarios_collision_bearing,
        "collision_bearing_scenarios": collision_scenarios,
        "collision_bearing_transitions": collision_bearing_transitions,
        "equivalent_transitions": equivalent,
        "transition_failures": failures,
        "harness_errors": harness_errors,
        "command_errors": command_errors,
        "by_status": {key: int(by_status.get(key, 0)) for key in STATUSES},
        "by_installer": {
            name: {key: int(by_installer[name].get(key, 0)) for key in STATUSES}
            for name in installers
        },
        "by_template": {
            template: {
                key: int(by_template[template].get(key, 0)) for key in STATUSES
            }
            for template in sorted(by_template)
        },
        "kill_criterion": {
            "description": KILL_META[0][1],
            "required_collision_bearing_transitions": MIN_COLLISION_TRANSITIONS,
            "completed_transitions": completed_transitions,
            "collision_bearing_transitions_completed": collision_bearing_transitions,
            "evaluated": evaluated,
            "all_equivalent": all_equivalent,
            "triggered": triggered,
            "note": note,
        },
        "completed": completed,
    }
    return obs


def _check_corpus_doc(
    corpus: dict[str, Any] | None,
    fixtures: list[Fixture],
    errors: list[str],
) -> bool:
    if corpus is None:
        return False
    ok = True

    def mismatch(message: str) -> None:
        nonlocal ok
        ok = False
        errors.append(message)

    summary = corpus.get("summary")
    if not isinstance(summary, dict):
        mismatch("corpus.summary missing or invalid")
        summary = {}
    tags: Counter[str] = Counter()
    for fixture in fixtures:
        for tag in fixture.tags:
            tags[tag] += 1
    expected_summary = {
        "fixtures": len(fixtures),
        "synthetic_fixtures": sum(1 for f in fixtures if not f.is_real),
        "real_fixtures": sum(1 for f in fixtures if f.is_real),
        "controls": sum(1 for f in fixtures if "control" in f.tags),
        "failure_fixtures": sum(1 for f in fixtures if "failure" in f.tags),
        "collision_bearing_fixtures": sum(
            1 for f in fixtures if collision_summary(f)
        ),
        "expected_failure_pairs": sum(len(f.expected_failures) for f in fixtures),
        "tags": dict(sorted(tags.items())),
    }
    for key, value in expected_summary.items():
        if summary.get(key) != value:
            mismatch(
                f"corpus.summary.{key} mismatch: checked-in={summary.get(key)!r} "
                f"recomputed={value!r}"
            )
    entries = corpus.get("fixtures")
    if not isinstance(entries, list) or len(entries) != len(fixtures):
        mismatch("corpus.fixtures missing or wrong length")
        return ok
    for fixture, entry in zip(fixtures, entries):
        if not isinstance(entry, dict):
            mismatch(f"corpus fixture entry for {fixture.id} is not an object")
            continue
        expected_entry = {
            "id": fixture.id,
            "kind": "real" if fixture.is_real else "synthetic",
            "tags": list(fixture.tags),
            "lock_a": [
                {"name": name, "version": version}
                for name, version in fixture.lock_a
            ],
            "lock_b": [
                {"name": name, "version": version}
                for name, version in fixture.lock_b
            ],
            "expected_failures": [
                {"installer": installer, "kind": kind}
                for installer, kind in fixture.expected_failures
            ],
            "real_wheels": list(fixture.real_wheels),
            "real_tier": fixture.real_tier,
        }
        for key, value in expected_entry.items():
            if entry.get(key) != value:
                mismatch(f"corpus fixture {fixture.id}: {key} mismatch")
        wheels = entry.get("wheels")
        expected_wheels = [spec.to_dict() for spec in fixture.wheels]
        if not isinstance(wheels, list) or len(wheels) != len(expected_wheels):
            mismatch(f"corpus fixture {fixture.id}: wheels mismatch")
        else:
            for expected_wheel, wheel in zip(expected_wheels, wheels):
                if not isinstance(wheel, dict) or any(
                    wheel.get(key) != expected_wheel.get(key)
                    for key in ("name", "version", "filename", "sha256", "size")
                ):
                    mismatch(f"corpus fixture {fixture.id}: wheel digest mismatch")
                    break
        real_manifest = entry.get("real_wheel_manifest")
        if not isinstance(real_manifest, list) or len(real_manifest) != len(
            fixture.real_wheels
        ):
            mismatch(f"corpus fixture {fixture.id}: real_wheel_manifest mismatch")
        if entry.get("collisions") != collision_summary(fixture):
            mismatch(f"corpus fixture {fixture.id}: collisions mismatch")
    return ok


def _check_failure_kinds_doc(
    kinds_doc: dict[str, Any] | None,
    kind_results: list[dict[str, Any]],
    obs: dict[str, Any],
    errors: list[str],
) -> bool:
    if kinds_doc is None:
        return False
    ok = True

    def mismatch(message: str) -> None:
        nonlocal ok
        ok = False
        errors.append(message)

    summary = kinds_doc.get("summary")
    if not isinstance(summary, dict):
        mismatch("failure-kinds.summary missing or invalid")
        summary = {}
    verified_ids = [entry["id"] for entry in kind_results if entry["verified"]]
    unverified_ids = [entry["id"] for entry in kind_results if not entry["verified"]]
    expected_summary = {
        "declared": len(kind_results),
        "verified": len(verified_ids),
        "unverified_ids": unverified_ids,
        "verified_ids": verified_ids,
        "observed_transitions": sum(
            entry["observed_transitions"] for entry in kind_results
        ),
        "expected_total": obs["expected_failure_pairs_total"],
        "expected_observed": obs["expected_failure_pairs_observed"],
        "missing_expected": obs["missing_expected_failures"],
        "unexpected_failures": obs["unexpected_failures"],
        "undeclared_expected_kinds": obs["undeclared_expected_kinds"],
    }
    for key, value in expected_summary.items():
        if summary.get(key) != value:
            mismatch(
                f"failure-kinds.summary.{key} mismatch: "
                f"checked-in={summary.get(key)!r} recomputed={value!r}"
            )
    entries = kinds_doc.get("kinds")
    if not isinstance(entries, list) or len(entries) != len(kind_results):
        mismatch("failure-kinds.kinds missing or wrong length")
        return ok
    for expected_entry, entry in zip(kind_results, entries):
        if not isinstance(entry, dict):
            mismatch(f"failure-kinds entry {expected_entry['id']} is not an object")
            continue
        if (
            entry.get("id") != expected_entry["id"]
            or entry.get("verified") != expected_entry["verified"]
            or entry.get("observed_transitions")
            != expected_entry["observed_transitions"]
        ):
            mismatch(f"failure-kinds entry {expected_entry['id']} disagrees with recomputation")
        representative = entry.get("representative_check")
        if isinstance(representative, dict):
            if (
                representative.get("status") != expected_entry["status"]
                or representative.get("expected_only_fresh_ok")
                != expected_entry["expected_only_fresh_ok"]
                or representative.get("expected_only_incremental_ok")
                != expected_entry["expected_only_incremental_ok"]
            ):
                mismatch(
                    f"failure-kinds representative check {expected_entry['id']} "
                    "disagrees with recomputation"
                )
    return ok


def _check_results_doc(
    results: dict[str, Any] | None,
    obs: dict[str, Any],
    fixtures: list[Fixture],
    matrix_obs: dict[str, Any],
    minimized_met: bool,
    three_met: bool,
    verified_ids: list[str],
    materialization_details: list[dict[str, Any]],
    errors: list[str],
) -> bool:
    if results is None:
        return False
    ok = True

    def mismatch(message: str) -> None:
        nonlocal ok
        ok = False
        errors.append(message)

    expected_summary = {
        "fixtures": obs["fixtures"],
        "synthetic_fixtures": obs["synthetic_fixtures"],
        "real_fixtures": obs["real_fixtures"],
        "installers": obs["installers"],
        "expected_transition_count": obs["expected_transitions"],
        "completed_transition_count": obs["transitions"],
        "transitions": obs["transitions"],
        "equivalent_transitions": obs["equivalent_transitions"],
        "transition_failures": obs["transition_failures"],
        "harness_errors": obs["harness_errors"],
        "by_status": obs["by_status"],
        "by_installer": obs["by_installer"],
        "clean_fixtures": obs["clean_fixtures"],
        "clean_transitions": obs["clean_transitions"],
        "clean_fixtures_equivalent": obs["clean_fixtures_equivalent"],
        "failure_fixtures": obs["failure_fixtures"],
        "expected_failure_pairs_total": obs["expected_failure_pairs_total"],
        "expected_failure_pairs_observed": obs["expected_failure_pairs_observed"],
        "missing_expected_failures": obs["missing_expected_failures"],
        "unexpected_failures": obs["unexpected_failures"],
        "undeclared_expected_kinds": obs["undeclared_expected_kinds"],
        "failure_kinds_declared": obs["failure_kinds_declared"],
        "failure_kinds_verified": obs["failure_kinds_verified"],
        "failure_kinds_unverified_ids": [
            entry["id"] for entry in obs["kind_results"] if not entry["verified"]
        ],
        "observed_failure_kind_transitions": obs[
            "observed_failure_kind_transitions"
        ],
    }
    summary = results.get("summary")
    if not isinstance(summary, dict):
        mismatch("results.summary missing or invalid")
        summary = {}
    for key, value in expected_summary.items():
        if summary.get(key) != value:
            mismatch(
                f"results.summary.{key} mismatch: checked-in={summary.get(key)!r} "
                f"recomputed={value!r}"
            )

    criteria = results.get("criteria")
    if not isinstance(criteria, dict):
        mismatch("results.criteria missing or invalid")
        criteria = {}
    expected_criteria = {
        "all_installers_available": obs["installers_available"],
        "pinned_installer_versions": obs["pinned_versions_ok"],
        "detected_installer_versions": {"uv": EXPECTED_UV, "pip": EXPECTED_PIP},
        "pinned_versions_expected": {"uv": EXPECTED_UV, "pip": EXPECTED_PIP},
        "all_installers_exercised": obs["all_installers_exercised"],
        "all_requested_fixtures_executed": obs["all_fixtures_executed"],
        "clean_fixtures_equivalent": obs["clean_fixtures_equivalent"],
        "all_expected_failures_observed": bool(
            obs["expected_failure_pairs_total"] > 0
            and obs["expected_failure_pairs_observed"]
            == obs["expected_failure_pairs_total"]
            and obs["missing_expected_failures"] == 0
            and obs["undeclared_expected_kinds"] == 0
        ),
        "no_unexpected_failures": obs["unexpected_failures"] == 0,
        "all_declared_failure_kinds_verified": bool(
            len(obs["kind_results"]) > 0
            and obs["failure_kinds_verified"] == len(obs["kind_results"])
            and not any(
                not entry["verified"] for entry in obs["kind_results"]
            )
        ),
        "at_least_three_distinct_failure_kinds": obs["failure_kinds_verified"] >= 3,
        "no_harness_errors": obs["harness_errors"] == 0,
        "fixtures": obs["fixtures"],
        "transitions": obs["transitions"],
    }
    for key, value in expected_criteria.items():
        if criteria.get(key) != value:
            mismatch(
                f"results.criteria.{key} mismatch: checked-in={criteria.get(key)!r} "
                f"recomputed={value!r}"
            )

    expectations = results.get("expectations")
    if not isinstance(expectations, dict):
        mismatch("results.expectations missing or invalid")
    else:
        if expectations.get("expected_total") != obs["expected_failure_pairs_total"]:
            mismatch("results.expectations.expected_total mismatch")
        if (
            expectations.get("expected_observed")
            != obs["expected_failure_pairs_observed"]
        ):
            mismatch("results.expectations.expected_observed mismatch")
        if expectations.get("missing"):
            mismatch("results.expectations.missing is not empty")
        if expectations.get("unexpected"):
            mismatch("results.expectations.unexpected is not empty")
        if expectations.get("undeclared_kinds"):
            mismatch("results.expectations.undeclared_kinds is not empty")
        if expectations.get("harness_errors"):
            mismatch("results.expectations.harness_errors is not empty")
    if results.get("harness_errors"):
        mismatch("results.harness_errors is not empty")
    fixture_ids = [fixture.id for fixture in fixtures]
    if results.get("fixture_ids") != fixture_ids:
        mismatch("results.fixture_ids mismatch")
    if results.get("installers") != obs["installers"]:
        mismatch("results.installers mismatch")

    proposal = results.get("proposal")
    if not isinstance(proposal, dict):
        mismatch("results.proposal missing or invalid")
        proposal = {}
    three = proposal.get("three_distinct_transition_failures")
    if not isinstance(three, dict):
        mismatch("results.proposal.three_distinct_transition_failures missing")
    else:
        if three.get("met") != three_met:
            mismatch("results.proposal.three_distinct_transition_failures.met mismatch")
        if three.get("verified_kinds") != len(verified_ids):
            mismatch(
                "results.proposal.three_distinct_transition_failures.verified_kinds mismatch"
            )
        if three.get("verified_kind_ids") != verified_ids:
            mismatch(
                "results.proposal.three_distinct_transition_failures.verified_kind_ids mismatch"
            )
    minimized = proposal.get("minimized_upstream_ready_fixtures")
    if not isinstance(minimized, dict):
        mismatch("results.proposal.minimized_upstream_ready_fixtures missing")
    else:
        if minimized.get("met") != minimized_met:
            mismatch("results.proposal.minimized_upstream_ready_fixtures.met mismatch")
        expected_fixtures = [
            {
                "kind_id": detail["kind_id"],
                "representative_fixture": detail["fixture_id"],
                "synthetic_minimal": detail["valid"] and detail["deterministic"],
            }
            for detail in materialization_details
        ]
        if minimized.get("fixtures") != expected_fixtures:
            mismatch("results.proposal.minimized_upstream_ready_fixtures.fixtures mismatch")
    if proposal.get("success") != bool(three_met and minimized_met):
        mismatch("results.proposal.success mismatch")
    kill_proposal = proposal.get("kill_criterion_100_collision_transitions")
    if matrix_obs["available"]:
        if not isinstance(kill_proposal, dict):
            mismatch("results.proposal.kill_criterion_100_collision_transitions missing")
        else:
            expected_kill = {
                "evaluated": matrix_obs["kill_criterion"]["evaluated"],
                "triggered": matrix_obs["kill_criterion"]["triggered"],
                "completed_transitions": matrix_obs["completed_transitions"],
                "transition_failures": matrix_obs["transition_failures"],
            }
            for key, value in expected_kill.items():
                if kill_proposal.get(key) != value:
                    mismatch(
                        f"results.proposal.kill_criterion_100_collision_transitions.{key} "
                        "mismatch"
                    )
    return ok


def _check_matrix_doc(
    matrix: dict[str, Any] | None,
    matrix_obs: dict[str, Any],
    errors: list[str],
) -> bool:
    if matrix is None or not matrix_obs["available"]:
        return False
    ok = True

    def mismatch(message: str) -> None:
        nonlocal ok
        ok = False
        errors.append(message)

    summary = matrix.get("summary")
    if not isinstance(summary, dict):
        mismatch("matrix.summary missing or invalid")
        summary = {}
    expected_summary_keys = (
        "scenarios",
        "installers",
        "expected_transitions",
        "completed_transitions",
        "all_scenarios_collision_bearing",
        "collision_bearing_scenarios",
        "collision_bearing_transitions",
        "equivalent_transitions",
        "transition_failures",
        "harness_errors",
        "by_status",
        "by_installer",
        "by_template",
    )
    for key in expected_summary_keys:
        if summary.get(key) != matrix_obs[key]:
            mismatch(
                f"matrix.summary.{key} mismatch: checked-in={summary.get(key)!r} "
                f"recomputed={matrix_obs[key]!r}"
            )
    kill = summary.get("kill_criterion")
    if not isinstance(kill, dict):
        mismatch("matrix.summary.kill_criterion missing or invalid")
        kill = {}
    for key, value in matrix_obs["kill_criterion"].items():
        if kill.get(key) != value:
            mismatch(
                f"matrix.summary.kill_criterion.{key} mismatch: "
                f"checked-in={kill.get(key)!r} recomputed={value!r}"
            )

    criteria = matrix.get("criteria")
    if not isinstance(criteria, dict):
        mismatch("matrix.criteria missing or invalid")
        criteria = {}
    completed = matrix_obs["completed_transitions"]
    collision = matrix_obs["collision_bearing_transitions"]
    failures = matrix_obs["transition_failures"]
    harness_errors = matrix_obs["harness_errors"]
    all_scenarios = matrix_obs["all_scenarios_collision_bearing"]
    all_installers = all(
        sum(matrix_obs["by_installer"][name].values()) > 0
        for name in matrix_obs["installers"]
    )
    expected_criteria = {
        "at_least_100_collision_bearing_transitions_completed": bool(
            completed >= MIN_COLLISION_TRANSITIONS
            and collision >= MIN_COLLISION_TRANSITIONS
        ),
        "all_scenarios_collision_bearing": all_scenarios,
        "all_installers_exercised": all_installers,
        "no_harness_errors": harness_errors == 0,
        "transition_failures_found": failures > 0,
        "kill_criterion_triggered": matrix_obs["kill_criterion"]["triggered"],
    }
    expected_criteria["health_ok"] = bool(
        all_scenarios and all_installers and harness_errors == 0
    )
    expected_criteria["success"] = bool(
        expected_criteria[
            "at_least_100_collision_bearing_transitions_completed"
        ]
        and all_scenarios
        and all_installers
        and harness_errors == 0
        and failures > 0
    )
    for key, value in expected_criteria.items():
        if criteria.get(key) != value:
            mismatch(
                f"matrix.criteria.{key} mismatch: checked-in={criteria.get(key)!r} "
                f"recomputed={value!r}"
            )
    if matrix.get("completed") != matrix_obs["completed"]:
        mismatch(
            f"matrix.completed mismatch: checked-in={matrix.get('completed')!r} "
            f"recomputed={matrix_obs['completed']!r}"
        )
    return ok


def _fail_closed_payload(root: Path, reason: str) -> dict[str, Any]:
    hashes, missing = collect_evidence_hashes(root)
    criteria = [
        {
            "id": criterion_id,
            "description": description,
            "threshold": threshold,
            "observed": {"error": reason},
            "passed": False,
        }
        for criterion_id, description, threshold in CRITERIA_META
    ]
    kills = [
        {
            "id": kill_id,
            "description": description,
            "observed": {"error": reason, "evaluated": False},
            "triggered": False,
            "evaluated": False,
        }
        for kill_id, description in KILL_META
    ]
    flags = {
        "evidence_present": not missing,
        "evidence_parseable": False,
        "curated_rows_valid": False,
        "curated_checked_in_consistent": False,
        "matrix_rows_valid": False,
        "matrix_checked_in_consistent": False,
        "failure_kinds_checked_in_consistent": False,
        "corpus_checked_in_consistent": False,
        "materialization_deterministic": False,
        "kill_criterion_evaluated": False,
        "fail_closed": True,
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "project": PROJECT_NAME,
        "version": __version__,
        "all_success_passed": False,
        "kill_triggered": False,
        "fail_closed": True,
        "gate_passed": False,
        "failure_reasons": [reason],
        "flags": flags,
        "criteria": criteria,
        "kills": kills,
        "evidence_hashes": hashes,
    }


def compute_gate(root: Path | str = PROJECT_ROOT) -> dict[str, Any]:
    root_path = Path(root)
    try:
        return _compute_gate_inner(root_path)
    except Exception as exc:  # fail closed on any unexpected error
        return _fail_closed_payload(
            root_path, f"gate evaluation error: {type(exc).__name__}: {exc}"
        )


def _compute_gate_inner(root: Path) -> dict[str, Any]:
    evidence_errors: list[str] = []
    curated_validation_errors: list[str] = []
    matrix_validation_errors: list[str] = []
    materialization_errors: list[str] = []
    consistency_errors: list[str] = []
    hashes, missing_evidence = collect_evidence_hashes(root)
    for rel in missing_evidence:
        evidence_errors.append(f"missing evidence file {rel}")

    results = _load_json(root / "reports" / "results.json", "reports/results.json", evidence_errors)
    matrix = _load_json(root / "reports" / "matrix.json", "reports/matrix.json", evidence_errors)
    kinds_doc = _load_json(
        root / "reports" / "failure-kinds.json", "reports/failure-kinds.json", evidence_errors
    )
    corpus = _load_json(root / "reports" / "corpus.json", "reports/corpus.json", evidence_errors)

    fixtures = list(curated_fixtures())
    kinds = list(failure_kinds())
    curated_obs = _recompute_curated(
        results, fixtures, kinds, curated_validation_errors
    )
    materialization_details: list[dict[str, Any]] = []
    for entry in curated_obs["kind_results"]:
        if entry["verified"]:
            fixture = next(
                (item for item in fixtures if item.id == entry["representative_fixture"]),
                None,
            )
            if fixture is not None:
                materialization_details.append(
                    {
                        "kind_id": entry["id"],
                        **_materialize_check(fixture),
                    }
                )
    for detail in materialization_details:
        if not detail["valid"]:
            materialization_errors.append(
                f"materialization invalid for {detail['fixture_id']}: {detail['error']}"
            )
        if not detail["deterministic"]:
            materialization_errors.append(
                f"materialization not deterministic for {detail['fixture_id']}"
            )
    verified_ids = list(curated_obs["failure_kind_ids"])
    minimal_ok = sum(
        1
        for detail in materialization_details
        if detail["valid"] and detail["deterministic"]
    )
    three_met = bool(
        len(verified_ids) >= MIN_FAILURE_KINDS
        and len(verified_ids) == len(kinds)
        and not curated_obs["undeclared_expected_kinds"]
    )
    minimized_met = bool(
        three_met
        and len(materialization_details) == len(verified_ids)
        and minimal_ok == len(verified_ids)
    )

    matrix_obs = _recompute_matrix(
        matrix, evidence_errors, matrix_validation_errors
    )

    corpus_consistent = (
        _check_corpus_doc(corpus, fixtures, consistency_errors)
        if corpus is not None
        else False
    )
    failure_kinds_consistent = (
        _check_failure_kinds_doc(
            kinds_doc, curated_obs["kind_results"], curated_obs, consistency_errors
        )
        if kinds_doc is not None
        else False
    )
    results_consistent = (
        _check_results_doc(
            results,
            curated_obs,
            fixtures,
            matrix_obs,
            minimized_met,
            three_met,
            verified_ids,
            materialization_details,
            consistency_errors,
        )
        if results is not None
        else False
    )
    matrix_consistent = (
        _check_matrix_doc(matrix, matrix_obs, consistency_errors)
        if matrix is not None
        else False
    )

    flags = {
        "evidence_present": not missing_evidence,
        "evidence_parseable": bool(
            results is not None and matrix is not None and kinds_doc is not None and corpus is not None
        )
        and not evidence_errors,
        "curated_rows_valid": bool(curated_obs["rows_valid"])
        and not curated_validation_errors,
        "matrix_rows_valid": bool(matrix_obs["rows_valid"])
        and not matrix_validation_errors,
        "curated_checked_in_consistent": bool(results_consistent),
        "matrix_checked_in_consistent": bool(matrix_consistent),
        "failure_kinds_checked_in_consistent": bool(failure_kinds_consistent),
        "corpus_checked_in_consistent": bool(corpus_consistent),
        "materialization_deterministic": bool(
            minimized_met and minimal_ok == len(verified_ids)
        ),
        "kill_criterion_evaluated": bool(
            matrix_obs["kill_criterion"]["evaluated"]
        ),
        "fail_closed": True,
    }

    s1_passed = bool(
        three_met
        and curated_obs["failure_kinds_verified"] >= MIN_FAILURE_KINDS
        and curated_obs["failure_kinds_verified"] == len(kinds)
        and curated_obs["rows_valid"]
        and not curated_obs["undeclared_expected_kinds"]
        and all(entry["verified"] for entry in curated_obs["kind_results"])
    )
    s2_passed = bool(
        minimized_met
        and len(verified_ids) >= MIN_FAILURE_KINDS
        and len(materialization_details) == len(verified_ids)
        and minimal_ok == len(verified_ids)
    )
    s3_passed = bool(
        curated_obs["fixtures"] == EXPECTED_CURATED_FIXTURES
        and curated_obs["synthetic_fixtures"] == EXPECTED_SYNTHETIC_FIXTURES
        and curated_obs["real_fixtures"] == EXPECTED_REAL_FIXTURES
        and curated_obs["transitions"] == EXPECTED_CURATED_TRANSITIONS
        and curated_obs["expected_transitions"] == EXPECTED_CURATED_TRANSITIONS
        and curated_obs["all_fixtures_executed"]
        and curated_obs["installers"] == list(INSTALLERS)
        and curated_obs["installers_available"]
        and curated_obs["pinned_versions_ok"]
        and curated_obs["all_installers_exercised"]
        and curated_obs["clean_fixtures"] == EXPECTED_CLEAN_FIXTURES
        and curated_obs["clean_transitions"] == EXPECTED_CLEAN_FIXTURES * len(INSTALLERS)
        and curated_obs["clean_fixtures_equivalent"]
        and curated_obs["expected_failure_pairs_total"] == EXPECTED_FAILURE_PAIRS
        and curated_obs["expected_failure_pairs_observed"] == EXPECTED_FAILURE_PAIRS
        and curated_obs["missing_expected_failures"] == 0
        and curated_obs["unexpected_failures"] == 0
        and curated_obs["undeclared_expected_kinds"] == 0
        and curated_obs["harness_errors"] == 0
        and curated_obs["command_errors"] == 0
        and curated_obs["rows_valid"]
        and not curated_validation_errors
        and curated_obs["failure_kinds_declared"] == len(kinds)
        and curated_obs["failure_kinds_verified"] == len(kinds)
        and results_consistent
        and corpus_consistent
        and failure_kinds_consistent
    )
    matrix_complete_ok = bool(
        matrix_obs["available"]
        and matrix_obs["completed"]
        and matrix_obs["completed_transitions"] == EXPECTED_MATRIX_TRANSITIONS
        and matrix_obs["expected_transitions"] == EXPECTED_MATRIX_TRANSITIONS
        and matrix_obs["scenarios"] == EXPECTED_SCENARIOS
    )
    s4_passed = bool(
        matrix_complete_ok
        and matrix_obs["rows_valid"]
        and not matrix_validation_errors
        and matrix_obs["all_scenarios_collision_bearing"]
        and matrix_obs["collision_bearing_scenarios"] == EXPECTED_SCENARIOS
        and matrix_obs["collision_bearing_transitions"] >= MIN_COLLISION_TRANSITIONS
        and all(
            sum(matrix_obs["by_installer"][name].values()) > 0
            for name in matrix_obs["installers"]
        )
        and matrix_obs["harness_errors"] == 0
        and matrix_obs["command_errors"] == 0
        and matrix_obs["transition_failures"] >= 1
        and matrix_consistent
    )

    kill = matrix_obs["kill_criterion"]
    kill_triggered = bool(kill["triggered"])
    kill_evaluated = bool(kill["evaluated"])

    criteria_observed = [
        {
            "id": "S1_distinct_failure_kinds",
            "description": CRITERIA_META[0][1],
            "threshold": CRITERIA_META[0][2],
            "observed": {
                "verified_kinds": curated_obs["failure_kinds_verified"],
                "verified_kind_ids": verified_ids,
                "declared_kinds": len(kinds),
                "unverified_kind_ids": [
                    entry["id"]
                    for entry in curated_obs["kind_results"]
                    if not entry["verified"]
                ],
                "undeclared_expected_kinds": curated_obs[
                    "undeclared_expected_kinds"
                ],
                "curated_rows_valid": curated_obs["rows_valid"],
            },
            "passed": s1_passed,
        },
        {
            "id": "S2_minimized_materializable_fixtures",
            "description": CRITERIA_META[1][1],
            "threshold": CRITERIA_META[1][2],
            "observed": {
                "verified_kinds": len(verified_ids),
                "minimal_fixtures_ok": minimal_ok,
                "fixtures": materialization_details,
            },
            "passed": s2_passed,
        },
        {
            "id": "S3_curated_suite_integrity",
            "description": CRITERIA_META[2][1],
            "threshold": CRITERIA_META[2][2],
            "observed": {
                "fixtures": curated_obs["fixtures"],
                "synthetic_fixtures": curated_obs["synthetic_fixtures"],
                "real_fixtures": curated_obs["real_fixtures"],
                "installers": curated_obs["installers"],
                "transitions": curated_obs["transitions"],
                "expected_transitions": curated_obs["expected_transitions"],
                "equivalent_transitions": curated_obs["equivalent_transitions"],
                "transition_failures": curated_obs["transition_failures"],
                "clean_fixtures": curated_obs["clean_fixtures"],
                "clean_transitions": curated_obs["clean_transitions"],
                "clean_fixtures_equivalent": curated_obs[
                    "clean_fixtures_equivalent"
                ],
                "expected_failure_pairs_total": curated_obs[
                    "expected_failure_pairs_total"
                ],
                "expected_failure_pairs_observed": curated_obs[
                    "expected_failure_pairs_observed"
                ],
                "missing_expected_failures": curated_obs[
                    "missing_expected_failures"
                ],
                "unexpected_failures": curated_obs["unexpected_failures"],
                "undeclared_expected_kinds": curated_obs[
                    "undeclared_expected_kinds"
                ],
                "harness_errors": curated_obs["harness_errors"],
                "command_errors": curated_obs["command_errors"],
                "installers_available": curated_obs["installers_available"],
                "pinned_versions_ok": curated_obs["pinned_versions_ok"],
                "all_installers_exercised": curated_obs["all_installers_exercised"],
                "all_fixtures_executed": curated_obs["all_fixtures_executed"],
                "rows_valid": curated_obs["rows_valid"],
                "checked_in_consistent": bool(
                    results_consistent and corpus_consistent and failure_kinds_consistent
                ),
            },
            "passed": s3_passed,
        },
        {
            "id": "S4_collision_matrix_health",
            "description": CRITERIA_META[3][1],
            "threshold": CRITERIA_META[3][2],
            "observed": {
                "available": matrix_obs["available"],
                "scenarios": matrix_obs["scenarios"],
                "installers": matrix_obs["installers"],
                "expected_transitions": matrix_obs["expected_transitions"],
                "completed_transitions": matrix_obs["completed_transitions"],
                "collision_bearing_scenarios": matrix_obs[
                    "collision_bearing_scenarios"
                ],
                "collision_bearing_transitions": matrix_obs[
                    "collision_bearing_transitions"
                ],
                "equivalent_transitions": matrix_obs["equivalent_transitions"],
                "transition_failures": matrix_obs["transition_failures"],
                "harness_errors": matrix_obs["harness_errors"],
                "command_errors": matrix_obs["command_errors"],
                "all_scenarios_collision_bearing": matrix_obs[
                    "all_scenarios_collision_bearing"
                ],
                "all_installers_exercised": all(
                    sum(matrix_obs["by_installer"][name].values()) > 0
                    for name in matrix_obs["installers"]
                ),
                "rows_valid": matrix_obs["rows_valid"],
                "completed": matrix_obs["completed"],
                "checked_in_consistent": bool(matrix_consistent),
            },
            "passed": s4_passed,
        },
    ]
    kills = [
        {
            "id": KILL_META[0][0],
            "description": KILL_META[0][1],
            "observed": {
                "required_collision_bearing_transitions": MIN_COLLISION_TRANSITIONS,
                "completed_collision_bearing_transitions": matrix_obs[
                    "collision_bearing_transitions"
                ],
                "transition_failures": matrix_obs["transition_failures"],
                "harness_errors": matrix_obs["harness_errors"],
                "evaluated": kill_evaluated,
                "all_equivalent": kill["all_equivalent"],
            },
            "triggered": kill_triggered,
            "evaluated": kill_evaluated,
        }
    ]

    all_success_passed = bool(all(criterion["passed"] for criterion in criteria_observed))
    integrity_ok = bool(
        flags["evidence_present"]
        and flags["evidence_parseable"]
        and flags["curated_rows_valid"]
        and flags["curated_checked_in_consistent"]
        and flags["matrix_rows_valid"]
        and flags["matrix_checked_in_consistent"]
        and flags["failure_kinds_checked_in_consistent"]
        and flags["corpus_checked_in_consistent"]
        and flags["materialization_deterministic"]
        and flags["kill_criterion_evaluated"]
    )
    gate_passed = bool(
        all_success_passed
        and not kill_triggered
        and kill_evaluated
        and integrity_ok
    )
    failure_reasons: list[str] = []
    failure_reasons.extend(evidence_errors)
    failure_reasons.extend(curated_validation_errors)
    failure_reasons.extend(matrix_validation_errors)
    failure_reasons.extend(materialization_errors)
    failure_reasons.extend(consistency_errors)
    for criterion in criteria_observed:
        if not criterion["passed"]:
            failure_reasons.append(f"success criterion failed: {criterion['id']}")
    if kill_triggered:
        failure_reasons.append("kill criterion triggered: K1_preserve_equivalence_100_collision_transitions")
    if not kill_evaluated:
        failure_reasons.append("kill criterion not evaluated: K1_preserve_equivalence_100_collision_transitions")
    for flag_name in (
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
    ):
        if not flags[flag_name]:
            failure_reasons.append(f"fail-closed flag false: {flag_name}")
    # Keep each reason once, preserving order.
    failure_reasons = list(dict.fromkeys(failure_reasons))
    if not gate_passed and not failure_reasons:
        failure_reasons.append("gate_passed is false")
    return {
        "schema_version": SCHEMA_VERSION,
        "project": PROJECT_NAME,
        "version": __version__,
        "all_success_passed": all_success_passed,
        "kill_triggered": kill_triggered,
        "fail_closed": True,
        "gate_passed": gate_passed,
        "failure_reasons": failure_reasons,
        "flags": flags,
        "criteria": criteria_observed,
        "kills": kills,
        "evidence_hashes": hashes,
    }


def write_gate(
    root: Path | str = PROJECT_ROOT, output: Path | str | None = None
) -> dict[str, Any]:
    root_path = Path(root)
    output_path = Path(output) if output is not None else root_path / "reports" / "gate.json"
    payload = compute_gate(root_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return payload


def check_gate_freshness(
    root: Path | str = PROJECT_ROOT, stored_path: Path | str | None = None
) -> tuple[bool, dict[str, Any]]:
    root_path = Path(root)
    stored = (
        Path(stored_path)
        if stored_path is not None
        else root_path / "reports" / "gate.json"
    )
    issues: list[str] = []
    try:
        stored_rel = stored.relative_to(root_path).as_posix()
    except ValueError:
        stored_rel = str(stored)
    if not stored.is_file():
        return False, {
            "issues": [f"missing {stored_rel}"],
            "stored_path": stored_rel,
        }
    try:
        stored_payload = json.loads(stored.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return False, {
            "issues": [f"cannot parse {stored_rel}: {exc}"],
            "stored_path": stored_rel,
        }
    if not isinstance(stored_payload, dict):
        return False, {
            "issues": [f"{stored_rel}: top-level JSON must be an object"],
            "stored_path": stored_rel,
        }
    fresh = compute_gate(root_path)
    compare_keys = (
        "schema_version",
        "project",
        "version",
        "all_success_passed",
        "kill_triggered",
        "fail_closed",
        "gate_passed",
        "failure_reasons",
        "flags",
        "criteria",
        "kills",
    )
    for key in compare_keys:
        if stored_payload.get(key) != fresh.get(key):
            issues.append(f"{stored_rel}: {key} is stale or differs from recomputation")
    stored_hashes = stored_payload.get("evidence_hashes")
    fresh_hashes = fresh.get("evidence_hashes", {})
    if not isinstance(stored_hashes, dict):
        issues.append(f"{stored_rel}: evidence_hashes missing or invalid")
        stored_hashes = {}
    for rel in sorted(set(stored_hashes) | set(fresh_hashes)):
        if stored_hashes.get(rel) != fresh_hashes.get(rel):
            issues.append(f"{stored_rel}: evidence hash mismatch for {rel}")
    return not issues, {
        "issues": issues,
        "stored_path": stored_rel,
        "recomputed": fresh,
        "stored": stored_payload,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(PROJECT_ROOT))
    parser.add_argument("--output", default=None)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify reports/gate.json is fresh and gate_passed is true; do not rewrite.",
    )
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    output = Path(args.output) if args.output else root / "reports" / "gate.json"
    if args.check:
        fresh, info = check_gate_freshness(root, output)
        for issue in info["issues"]:
            print(f"error: {issue}", file=sys.stderr)
        payload = info.get("recomputed")
        if not fresh or not isinstance(payload, dict) or not payload.get("gate_passed"):
            if isinstance(payload, dict) and not payload.get("gate_passed"):
                print("error: gate_passed is false", file=sys.stderr)
                for reason in payload.get("failure_reasons", [])[:30]:
                    print(f"  - {reason}", file=sys.stderr)
            return 1
        print(f"gate fresh and passed: {info.get('stored_path', output)}")
        return 0
    try:
        payload = write_gate(root, output)
    except Exception as exc:
        payload = _fail_closed_payload(
            root, f"gate evaluation failed: {type(exc).__name__}: {exc}"
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    summary = {
        "gate_passed": payload["gate_passed"],
        "all_success_passed": payload["all_success_passed"],
        "kill_triggered": payload["kill_triggered"],
        "criteria": {
            criterion["id"]: {
                "passed": criterion["passed"],
                "threshold": criterion["threshold"],
                "observed": criterion["observed"],
            }
            for criterion in payload["criteria"]
        },
        "kills": {
            kill["id"]: {
                "triggered": kill["triggered"],
                "evaluated": kill["evaluated"],
                "observed": kill["observed"],
            }
            for kill in payload["kills"]
        },
        "flags": payload["flags"],
        "failure_reasons": payload["failure_reasons"],
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if payload["gate_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
