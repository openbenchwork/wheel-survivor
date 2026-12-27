"""Curated-suite orchestration, failure-kind verification, and criteria."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from . import __version__
from .fixtures import Fixture, select_fixtures
from .kinds import (
    STATUS_DESCRIPTIONS,
    STATUSES,
    FailureKind,
    failure_kinds,
)
from .runner import INSTALLERS, SuiteRunner
from .snapshot import diff_paths
from .versions import PIP_VERSION, PROJECT_NAME, UV_VERSION


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_corpus_manifest(
    fixtures: Sequence[Fixture], skipped: Sequence[dict[str, Any]]
) -> dict[str, Any]:
    tags: Counter[str] = Counter()
    collision_fixtures = 0
    for fixture in fixtures:
        for tag in fixture.tags:
            tags[tag] += 1
        if fixture.to_dict(include_wheels=False)["collisions"]:
            collision_fixtures += 1
    summary = {
        "fixtures": len(fixtures),
        "synthetic_fixtures": sum(1 for item in fixtures if not item.is_real),
        "real_fixtures": sum(1 for item in fixtures if item.is_real),
        "controls": sum(1 for item in fixtures if "control" in item.tags),
        "failure_fixtures": sum(1 for item in fixtures if "failure" in item.tags),
        "collision_bearing_fixtures": collision_fixtures,
        "expected_failure_pairs": sum(len(item.expected_failures) for item in fixtures),
        "tags": dict(sorted(tags.items())),
    }
    return {
        "summary": summary,
        "fixtures": [item.to_dict() for item in fixtures],
        "skipped_real_fixtures": list(skipped),
    }


def verify_suite(
    transitions: Sequence[dict[str, Any]],
    fixtures: Sequence[Fixture],
    installers: Sequence[str],
    kinds: Sequence[FailureKind],
) -> tuple[dict[str, Any], dict[str, Any]]:
    fixture_map = {fixture.id: fixture for fixture in fixtures}
    transition_map = {
        (item["fixture_id"], item["installer"]): item for item in transitions
    }
    kind_ids = {kind.id for kind in kinds}
    observations: dict[str, list[dict[str, Any]]] = defaultdict(list)
    missing_expected: list[dict[str, Any]] = []
    unexpected_failures: list[dict[str, Any]] = []
    undeclared_kinds: list[dict[str, Any]] = []
    harness_errors: list[dict[str, Any]] = []
    expected_total = 0

    for transition in transitions:
        fixture = fixture_map[transition["fixture_id"]]
        fixture_id = transition["fixture_id"]
        installer = transition["installer"]
        for error in transition.get("harness_errors") or []:
            harness_errors.append(
                {"fixture_id": fixture_id, "installer": installer, **error}
            )
        expected_kind = fixture.expected_failure_for(installer)
        if expected_kind is not None:
            expected_total += 1
            if expected_kind not in kind_ids:
                undeclared_kinds.append(
                    {
                        "fixture_id": fixture_id,
                        "installer": installer,
                        "kind_id": expected_kind,
                    }
                )
            if transition["status"] == "transition_failure":
                diff = transition.get("diff") or {}
                observations[expected_kind].append(
                    {
                        "fixture_id": fixture_id,
                        "installer": installer,
                        "diff_counts": diff.get("counts"),
                        "diff_paths": diff_paths(diff) if diff else None,
                    }
                )
            else:
                missing_expected.append(
                    {
                        "fixture_id": fixture_id,
                        "installer": installer,
                        "expected_kind": expected_kind,
                        "status": transition["status"],
                    }
                )
        elif transition["status"] == "transition_failure":
            diff = transition.get("diff") or {}
            unexpected_failures.append(
                {
                    "fixture_id": fixture_id,
                    "installer": installer,
                    "diff_counts": diff.get("counts"),
                    "diff_paths": diff_paths(diff) if diff else None,
                }
            )

    # Ensure every declared expectation pair actually produced a transition.
    for fixture in fixtures:
        for installer in installers:
            if (fixture.id, installer) not in transition_map:
                expected_kind = fixture.expected_failure_for(installer)
                if expected_kind is not None:
                    expected_total += 1
                    missing_expected.append(
                        {
                            "fixture_id": fixture.id,
                            "installer": installer,
                            "expected_kind": expected_kind,
                            "status": "missing_transition",
                        }
                    )

    kind_entries: list[dict[str, Any]] = []
    verified_kinds: list[str] = []
    for kind in kinds:
        representative = transition_map.get(
            (kind.representative_fixture, kind.representative_installer)
        )
        observed = observations.get(kind.id, [])
        rep_check: dict[str, Any] | None = None
        fresh_ok = False
        incremental_ok = False
        verified = False
        if representative is not None:
            status = representative["status"]
            diff = representative.get("diff") or {}
            paths = diff_paths(diff) if diff else {
                "only_fresh": [],
                "only_incremental": [],
                "changed": [],
            }
            if status == "transition_failure" and diff:
                fresh_ok = all(
                    any(path.endswith(suffix) for path in paths["only_fresh"])
                    for suffix in kind.expected_only_fresh_suffixes
                )
                incremental_ok = all(
                    any(path.endswith(suffix) for path in paths["only_incremental"])
                    for suffix in kind.expected_only_incremental_suffixes
                )
                verified = bool(fresh_ok and incremental_ok and observed)
            rep_check = {
                "fixture_id": kind.representative_fixture,
                "installer": kind.representative_installer,
                "status": status,
                "expected_only_fresh_ok": fresh_ok,
                "expected_only_incremental_ok": incremental_ok,
                "diff_counts": diff.get("counts") if diff else None,
                "diff_paths": paths,
            }
        entry = kind.to_dict()
        entry.update(
            {
                "verified": verified,
                "observations": observed,
                "observed_transitions": len(observed),
                "representative_check": rep_check,
            }
        )
        kind_entries.append(entry)
        if verified:
            verified_kinds.append(kind.id)

    by_status = Counter(kind.status for kind in kinds)
    verified_by_status = Counter(
        kind.status for kind in kinds if kind.id in set(verified_kinds)
    )
    summary = {
        "declared": len(kinds),
        "verified": len(verified_kinds),
        "unverified_ids": [
            entry["id"] for entry in kind_entries if not entry["verified"]
        ],
        "verified_ids": verified_kinds,
        "by_status": {status: int(by_status.get(status, 0)) for status in STATUSES},
        "verified_by_status": {
            status: int(verified_by_status.get(status, 0)) for status in STATUSES
        },
        "observed_transitions": int(sum(len(observations.get(kind.id, [])) for kind in kinds)),
        "expected_total": expected_total,
        "expected_observed": int(
            sum(len(observations.get(kind.id, [])) for kind in kinds)
        ),
        "missing_expected": len(missing_expected),
        "unexpected_failures": len(unexpected_failures),
        "undeclared_expected_kinds": len(undeclared_kinds),
    }
    details = {
        "expected_total": expected_total,
        "expected_observed": summary["expected_observed"],
        "missing": missing_expected,
        "unexpected": unexpected_failures,
        "undeclared_kinds": undeclared_kinds,
        "harness_errors": harness_errors,
    }
    return {"summary": summary, "kinds": kind_entries}, details


def summarize_results(
    transitions: Sequence[dict[str, Any]],
    fixtures: Sequence[Fixture],
    installers: Sequence[str],
    kind_summary: dict[str, Any],
    verification: dict[str, Any],
    skipped: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    by_status: Counter[str] = Counter()
    by_installer: dict[str, Counter[str]] = {
        name: Counter() for name in installers
    }
    durations: list[float] = []
    for transition in transitions:
        by_status[transition["status"]] += 1
        by_installer.setdefault(transition["installer"], Counter())[
            transition["status"]
        ] += 1
        durations.append(float(transition.get("duration_s") or 0.0))

    clean_fixtures = [item for item in fixtures if not item.expected_failures]
    clean_ids = {item.id for item in clean_fixtures}
    clean_transitions = [
        item for item in transitions if item["fixture_id"] in clean_ids
    ]
    clean_equivalent = bool(clean_transitions) and all(
        item["status"] == "equivalent" for item in clean_transitions
    )
    expected_total = int(verification["expected_total"])
    expected_observed = int(verification["expected_observed"])
    missing_expected = len(verification["missing"])
    unexpected = len(verification["unexpected"])
    harness_errors = len(verification["harness_errors"])
    return {
        "fixtures": len(fixtures),
        "synthetic_fixtures": sum(1 for item in fixtures if not item.is_real),
        "real_fixtures": sum(1 for item in fixtures if item.is_real),
        "skipped_real_fixtures": len(skipped),
        "installers": list(installers),
        "expected_transition_count": len(fixtures) * len(installers),
        "completed_transition_count": len(transitions),
        "transitions": len(transitions),
        "equivalent_transitions": by_status.get("equivalent", 0),
        "transition_failures": by_status.get("transition_failure", 0),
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
        "clean_fixtures": len(clean_fixtures),
        "clean_transitions": len(clean_transitions),
        "clean_fixtures_equivalent": clean_equivalent,
        "failure_fixtures": sum(
            1 for item in fixtures if bool(item.expected_failures)
        ),
        "expected_failure_pairs_total": expected_total,
        "expected_failure_pairs_observed": expected_observed,
        "missing_expected_failures": missing_expected,
        "unexpected_failures": unexpected,
        "undeclared_expected_kinds": len(verification["undeclared_kinds"]),
        "failure_kinds_declared": kind_summary["declared"],
        "failure_kinds_verified": kind_summary["verified"],
        "failure_kinds_unverified_ids": list(kind_summary["unverified_ids"]),
        "observed_failure_kind_transitions": kind_summary["observed_transitions"],
        "total_duration_s": round(sum(durations), 3),
    }


def evaluate_criteria(
    summary: dict[str, Any],
    kind_summary: dict[str, Any],
    environment: dict[str, Any],
) -> dict[str, Any]:
    uv = environment.get("uv", {})
    pip = environment.get("pip", {})
    clean_ok = bool(summary["clean_fixtures_equivalent"])
    criteria = {
        "all_installers_available": bool(uv.get("available") and pip.get("available")),
        "pinned_installer_versions": (
            uv.get("detected") == UV_VERSION and pip.get("detected") == PIP_VERSION
        ),
        "detected_installer_versions": {
            "uv": uv.get("detected"),
            "pip": pip.get("detected"),
        },
        "pinned_versions_expected": {"uv": UV_VERSION, "pip": PIP_VERSION},
        "all_installers_exercised": all(
            summary.get("by_installer", {}).get(name, {}).get("equivalent", 0)
            + summary.get("by_installer", {}).get(name, {}).get("transition_failure", 0)
            + summary.get("by_installer", {}).get(name, {}).get("harness_error", 0)
            > 0
            for name in summary.get("installers", [])
        ),
        "all_requested_fixtures_executed": (
            summary["completed_transition_count"]
            == summary["expected_transition_count"]
        ),
        "clean_fixtures_equivalent": clean_ok,
        "all_expected_failures_observed": (
            summary["expected_failure_pairs_total"] > 0
            and summary["expected_failure_pairs_observed"]
            == summary["expected_failure_pairs_total"]
            and summary["missing_expected_failures"] == 0
            and summary["undeclared_expected_kinds"] == 0
        ),
        "no_unexpected_failures": summary["unexpected_failures"] == 0,
        "all_declared_failure_kinds_verified": (
            int(kind_summary["declared"]) > 0
            and int(kind_summary["verified"]) == int(kind_summary["declared"])
            and not kind_summary["unverified_ids"]
        ),
        "at_least_three_distinct_failure_kinds": (
            int(kind_summary["verified"]) >= 3
        ),
        "no_harness_errors": int(summary["harness_errors"]) == 0,
        "fixtures": summary["fixtures"],
        "transitions": summary["transitions"],
    }
    components = [
        criteria["all_installers_available"],
        criteria["pinned_installer_versions"],
        criteria["all_installers_exercised"],
        criteria["all_requested_fixtures_executed"],
        criteria["clean_fixtures_equivalent"],
        criteria["all_expected_failures_observed"],
        criteria["no_unexpected_failures"],
        criteria["all_declared_failure_kinds_verified"],
        criteria["at_least_three_distinct_failure_kinds"],
        criteria["no_harness_errors"],
    ]
    criteria["success"] = bool(all(components))
    return criteria


def proposal_status(
    kind_summary: dict[str, Any],
    fixtures: Sequence[Fixture],
    matrix_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    fixture_map = {item.id: item for item in fixtures}
    verified_ids = list(kind_summary.get("verified_ids") or [])
    kinds = failure_kinds()
    representative_ok = True
    details: list[dict[str, Any]] = []
    for kind in kinds:
        if kind.id not in verified_ids:
            continue
        fixture = fixture_map.get(kind.representative_fixture)
        minimized = bool(
            fixture is not None
            and not fixture.is_real
            and "failure" in fixture.tags
            and len(fixture.wheels) <= 4
        )
        representative_ok = representative_ok and minimized
        details.append(
            {
                "kind_id": kind.id,
                "representative_fixture": kind.representative_fixture,
                "synthetic_minimal": minimized,
            }
        )
    three_met = len(verified_ids) >= 3
    minimized_met = bool(three_met and representative_ok)
    result: dict[str, Any] = {
        "three_distinct_transition_failures": {
            "met": three_met,
            "verified_kinds": len(verified_ids),
            "verified_kind_ids": verified_ids,
            "detail": (
                f"{len(verified_ids)} declared failure kinds verified by reproduced "
                "fresh-vs-incremental snapshots."
            ),
        },
        "minimized_upstream_ready_fixtures": {
            "met": minimized_met,
            "detail": (
                "Synthetic fixtures have tiny deterministic wheels and can be "
                "materialized with `wheel-survivor materialize <fixture-id>`."
            ),
            "fixtures": details,
        },
        "success": bool(three_met and minimized_met),
    }
    if matrix_summary is not None:
        result["kill_criterion_100_collision_transitions"] = {
            "evaluated": bool(matrix_summary.get("kill_criterion", {}).get("evaluated")),
            "triggered": bool(matrix_summary.get("kill_criterion", {}).get("triggered")),
            "completed_transitions": matrix_summary.get("completed_transitions"),
            "transition_failures": matrix_summary.get("transition_failures"),
            "detail": matrix_summary.get("kill_criterion", {}).get("note"),
        }
    else:
        result["kill_criterion_100_collision_transitions"] = {
            "evaluated": False,
            "triggered": False,
            "detail": "See reports/matrix.json (run experiments/run_suite.py or run_matrix.py).",
        }
    return result


def run_curated(
    *,
    runtime_dir: Path | str = ".runtime",
    real_wheelhouse_path: Path | str | None = None,
    real_mode: str = "auto",
    installers: Sequence[str] = INSTALLERS,
    fixtures: Sequence[Fixture] | None = None,
    progress: Callable[[str], None] | None = None,
    keep_work: bool = False,
    runner: SuiteRunner | None = None,
) -> dict[str, Any]:
    """Run curated fixtures on selected installers and build report sections."""

    own_runner = runner is None
    if runner is None:
        runner = SuiteRunner(
            runtime_dir=runtime_dir,
            real_wheelhouse_path=real_wheelhouse_path,
            keep_work=keep_work,
            installers=installers,
        )
    try:
        selected, skipped = select_fixtures(
            real_mode=real_mode,
            real_wheelhouse=runner.real_wheelhouse,
            fixtures=fixtures,
        )
        transitions: list[dict[str, Any]] = []
        total = len(selected) * len(installers)
        index = 0
        for fixture in selected:
            for installer_name in installers:
                index += 1
                if progress:
                    progress(
                        f"[{index}/{total}] {fixture.id} [{installer_name}] ..."
                    )
                transition = runner.evaluate_transition(fixture, installer_name)
                transitions.append(transition)
                if progress:
                    progress(
                        f"[{index}/{total}] {fixture.id} [{installer_name}]: "
                        f"{transition['status']}"
                    )
        environment = runner.environment()
        generated_at = _now_iso()
        corpus = build_corpus_manifest(selected, skipped)
        corpus_payload = {
            "generated_at": generated_at,
            "project": PROJECT_NAME,
            "version": __version__,
            "summary": corpus["summary"],
            "fixtures": corpus["fixtures"],
            "skipped_real_fixtures": skipped,
        }
        kinds_payload, verification = verify_suite(
            transitions, selected, installers, failure_kinds()
        )
        summary = summarize_results(
            transitions,
            selected,
            installers,
            kinds_payload["summary"],
            verification,
            skipped,
        )
        criteria = evaluate_criteria(
            summary, kinds_payload["summary"], environment
        )
        proposal = proposal_status(kinds_payload["summary"], selected)
        results_payload = {
            "generated_at": generated_at,
            "project": PROJECT_NAME,
            "version": __version__,
            "environment": environment,
            "settings": {
                "real_mode": real_mode,
                "installers": list(installers),
                "python_requirement": "3.12",
            },
            "summary": summary,
            "criteria": criteria,
            "proposal": proposal,
            "transitions": transitions,
            "expectations": verification,
            "harness_errors": verification["harness_errors"],
            "fixture_ids": [item.id for item in selected],
            "installers": list(installers),
        }
        failure_kinds_payload = {
            "generated_at": generated_at,
            "project": PROJECT_NAME,
            "version": __version__,
            "summary": kinds_payload["summary"],
            "status_definitions": STATUS_DESCRIPTIONS,
            "kinds": kinds_payload["kinds"],
        }
        return {
            "generated_at": generated_at,
            "project": PROJECT_NAME,
            "version": __version__,
            "environment": environment,
            "corpus": corpus_payload,
            "results": results_payload,
            "failure_kinds": failure_kinds_payload,
        }
    finally:
        if own_runner:
            runner.close()
