"""JSON, CSV, and Markdown report export."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .snapshot import diff_paths

FIXED_STATUSES = ("equivalent", "transition_failure", "harness_error")


def _display_path(path: str) -> str:
    return (
        path.replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
        .replace("\x85", "\\x85")
    )


def write_json(path: Path | str, payload: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def write_summary_csv(suite: dict[str, Any], path: Path | str) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    transitions = suite["results"]["transitions"]
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(
            [
                "fixture_id",
                "title",
                "tags",
                "kind",
                "installer",
                "installer_version",
                "status",
                "expected_failure_kind",
                "diff_only_fresh_count",
                "diff_only_incremental_count",
                "diff_changed_count",
                "diff_links_count",
                "diff_dirs_count",
                "only_fresh_paths",
                "only_incremental_paths",
                "changed_paths",
                "harness_errors",
                "duration_s",
            ]
        )
        for item in transitions:
            diff = item.get("diff") or {}
            counts = diff.get("counts") or {}
            paths = diff_paths(diff) if diff else {
                "only_fresh": [],
                "only_incremental": [],
                "changed": [],
            }
            links_count = (
                int(counts.get("links_only_fresh", 0))
                + int(counts.get("links_only_incremental", 0))
                + int(counts.get("links_changed", 0))
            )
            dirs_count = int(counts.get("dirs_only_fresh", 0)) + int(
                counts.get("dirs_only_incremental", 0)
            )
            writer.writerow(
                [
                    item["fixture_id"],
                    item["title"],
                    ";".join(item.get("tags") or []),
                    item.get("kind"),
                    item["installer"],
                    item.get("installer_detected_version")
                    or item.get("installer_pinned_version")
                    or "",
                    item["status"],
                    item.get("expected_failure_kind") or "",
                    int(counts.get("only_fresh", 0)),
                    int(counts.get("only_incremental", 0)),
                    int(counts.get("changed", 0)),
                    links_count,
                    dirs_count,
                    ";".join(_display_path(p) for p in paths["only_fresh"]),
                    ";".join(_display_path(p) for p in paths["only_incremental"]),
                    ";".join(_display_path(p) for p in paths["changed"]),
                    len(item.get("harness_errors") or []),
                    item.get("duration_s"),
                ]
            )


def _bool(value: Any) -> str:
    return "true" if bool(value) else "false"


def _diff_summary_text(diff: dict[str, Any] | None) -> str:
    if not diff:
        return "—"
    counts = diff.get("counts") or {}
    paths = diff_paths(diff)
    parts: list[str] = []
    for key, label in (
        ("only_fresh", "only fresh"),
        ("only_incremental", "only incremental"),
        ("changed", "changed"),
    ):
        items = paths.get(key) or []
        if items:
            shown = ", ".join(f"`{_display_path(p)}`" for p in items[:4])
            if len(items) > 4:
                shown += f", +{len(items) - 4} more"
            parts.append(f"{label} ({counts.get(key, len(items))}): {shown}")
    if counts.get("links_only_fresh") or counts.get("links_only_incremental") or counts.get("links_changed"):
        parts.append(
            f"symlink diffs: {counts.get('links_only_fresh', 0)}/"
            f"{counts.get('links_only_incremental', 0)}/{counts.get('links_changed', 0)}"
        )
    if counts.get("dirs_only_fresh") or counts.get("dirs_only_incremental"):
        parts.append(
            f"directory diffs: {counts.get('dirs_only_fresh', 0)}/"
            f"{counts.get('dirs_only_incremental', 0)}"
        )
    return "; ".join(parts) if parts else "no file differences"


def format_summary_markdown(
    suite: dict[str, Any],
    *,
    matrix: dict[str, Any] | None = None,
) -> str:
    environment = suite.get("environment", {})
    results = suite["results"]
    summary = results["summary"]
    criteria = results["criteria"]
    proposal = results["proposal"]
    corpus = suite["corpus"]
    kinds_payload = suite["failure_kinds"]
    kind_summary = kinds_payload["summary"]
    transitions = results["transitions"]

    lines: list[str] = [
        "# Wheel Survivor upgrade-path equivalence snapshot",
        "",
        f"Generated: {results.get('generated_at', '')}  ",
        f"Python: {environment.get('python', 'unknown')} · "
        f"platform: {environment.get('platform', 'unknown')}  ",
        f"CPU: {environment.get('cpu', 'unknown')}  ",
        f"Installers: uv {environment.get('uv', {}).get('detected')} "
        f"(pinned {environment.get('uv', {}).get('pinned')}), "
        f"pip {environment.get('pip', {}).get('detected')} "
        f"(pinned {environment.get('pip', {}).get('pinned')})  ",
        f"Venv creator: {environment.get('venv_creator', 'unknown')}",
        "",
        "## Project criteria",
        "",
        "| Criterion | Result |",
        "|---|---|",
        f"| All installers available | {_bool(criteria['all_installers_available'])} |",
        f"| Pinned installer versions | {_bool(criteria['pinned_installer_versions'])} "
        f"(uv {criteria['detected_installer_versions']['uv']}, pip "
        f"{criteria['detected_installer_versions']['pip']}) |",
        f"| All installers exercised | {_bool(criteria['all_installers_exercised'])} |",
        f"| All requested fixtures executed | {_bool(criteria['all_requested_fixtures_executed'])} "
        f"({summary['transitions']}/{summary['expected_transition_count']} transitions) |",
        f"| Clean fixtures equivalent | {_bool(criteria['clean_fixtures_equivalent'])} "
        f"({summary['clean_fixtures']} fixtures, {summary['clean_transitions']} transitions) |",
        f"| All expected failures observed | {_bool(criteria['all_expected_failures_observed'])} "
        f"({summary['expected_failure_pairs_observed']}/{summary['expected_failure_pairs_total']}) |",
        f"| No unexpected failures | {_bool(criteria['no_unexpected_failures'])} |",
        f"| All declared failure kinds verified | {_bool(criteria['all_declared_failure_kinds_verified'])} "
        f"({summary['failure_kinds_verified']}/{summary['failure_kinds_declared']}) |",
        f"| At least 3 distinct failure kinds | {_bool(criteria['at_least_three_distinct_failure_kinds'])} "
        f"({summary['failure_kinds_verified']}) |",
        f"| Zero harness errors | {_bool(criteria['no_harness_errors'])} |",
        f"| **Success** | **{_bool(criteria['success'])}** |",
        "",
        "## Proposal status",
        "",
        "| Proposal item | Met | Detail |",
        "|---|---|---|",
        f"| Three distinct reproducible transition failures | "
        f"{_bool(proposal['three_distinct_transition_failures']['met'])} | "
        f"{proposal['three_distinct_transition_failures']['detail']} |",
        f"| Minimized upstream-ready fixtures | "
        f"{_bool(proposal['minimized_upstream_ready_fixtures']['met'])} | "
        f"{proposal['minimized_upstream_ready_fixtures']['detail']} |",
        "",
    ]
    if "kill_criterion_100_collision_transitions" in proposal:
        kill = proposal["kill_criterion_100_collision_transitions"]
        lines.extend(
            [
                f"Kill criterion (100 collision-bearing transitions): evaluated="
                f"{_bool(kill.get('evaluated'))}, triggered={_bool(kill.get('triggered'))} — "
                f"{kill.get('detail')}",
                "",
            ]
        )

    lines.extend(
        [
            "## Corpus and outcome summary",
            "",
            "| Metric | Value |",
            "|---|---:|",
            f"| Curated fixtures | {summary['fixtures']} "
            f"({summary['synthetic_fixtures']} synthetic, {summary['real_fixtures']} real) |",
            f"| Controls / clean fixtures | {summary['clean_fixtures']} |",
            f"| Declared failure fixtures | {summary['failure_fixtures']} |",
            f"| Skipped real fixtures | {summary['skipped_real_fixtures']} |",
            f"| Transition runs | {summary['transitions']} |",
            f"| Equivalent transitions | {summary['equivalent_transitions']} |",
            f"| Transition failures | {summary['transition_failures']} |",
            f"| Harness errors | {summary['harness_errors']} |",
            f"| Failure kinds declared / verified | {kind_summary['declared']} / {kind_summary['verified']} |",
            f"| Expected failure pairs observed | {summary['expected_failure_pairs_observed']}"
            f" / {summary['expected_failure_pairs_total']} |",
            f"| Missing expected failures | {summary['missing_expected_failures']} |",
            f"| Unexpected failures | {summary['unexpected_failures']} |",
            f"| Total installer duration | {summary['total_duration_s']} s |",
            "",
            "## Installer matrix",
            "",
            "| Installer | Pinned | Detected | Equivalent | Transition failures | Harness errors |",
            "|---|---|---|---:|---:|---:|",
        ]
    )
    for name in summary["installers"]:
        install_env = environment.get(name, {})
        stats = summary["by_installer"][name]
        lines.append(
            f"| `{name}` | {install_env.get('pinned')} | {install_env.get('detected')} | "
            f"{stats['equivalent']} | {stats['transition_failure']} | {stats['harness_error']} |"
        )

    lines.extend(
        [
            "",
            "## Failure kinds",
            "",
            "| Kind | Status | Affected installers | Verified | Observed transitions | Representative fixture / installer | Title |",
            "|---|---|---|---:|---:|---|---|",
        ]
    )
    for kind in kinds_payload["kinds"]:
        lines.append(
            f"| `{kind['id']}` | `{kind['status']}` | {', '.join(kind['affected_installers'])} | "
            f"{_bool(kind['verified'])} | {kind['observed_transitions']} | "
            f"`{kind['representative_fixture']}` [{kind['representative_installer']}] | "
            f"{kind['title']} |"
        )

    lines.extend(
        [
            "",
            "## Fixture results",
            "",
            "| Fixture | Tags | Expected | uv | pip | Diff |",
            "|---|---|---|---|---|---|",
        ]
    )
    by_fixture: dict[str, dict[str, dict[str, Any]]] = {}
    for item in transitions:
        by_fixture.setdefault(item["fixture_id"], {})[item["installer"]] = item
    for fixture in corpus["fixtures"]:
        fixture_id = fixture["id"]
        expected = fixture["expected_failures"]
        expected_text = (
            ", ".join(f"{entry['installer']}:{entry['kind']}" for entry in expected)
            if expected
            else "—"
        )
        installer_cells = []
        diff_texts = []
        for name in summary["installers"]:
            item = by_fixture.get(fixture_id, {}).get(name)
            if item is None:
                installer_cells.append("missing")
                continue
            label = item["status"]
            if item.get("diff") and item["status"] == "transition_failure":
                label += f" ({_diff_summary_text(item['diff'])})"
            installer_cells.append(label)
            if item.get("diff") and not item["diff"]["is_equivalent"]:
                diff_texts.append(f"{name}: {_diff_summary_text(item['diff'])}")
        # Keep the fixture table compact; detailed diffs follow below.
        short_cells = [cell.split(" (", 1)[0] for cell in installer_cells]
        diff_count = sum(
            int((item.get("diff") or {}).get("counts", {}).get("only_fresh", 0))
            + int((item.get("diff") or {}).get("counts", {}).get("only_incremental", 0))
            + int((item.get("diff") or {}).get("counts", {}).get("changed", 0))
            for item in by_fixture.get(fixture_id, {}).values()
        )
        shorter = (
            "identical"
            if diff_count == 0
            else "; ".join(diff_texts)
        )
        lines.append(
            f"| `{fixture_id}` | {', '.join(fixture['tags'])} | {expected_text} | "
            + " | ".join(short_cells)
            + f" | {shorter} |"
        )
    if corpus.get("skipped_real_fixtures"):
        lines.extend(["", "Skipped real fixtures:", ""])
        for skipped in corpus["skipped_real_fixtures"]:
            lines.append(f"- `{skipped['fixture_id']}`: {skipped['reason']}")

    lines.extend(["", "## Representative failure differences", ""])
    for kind in kinds_payload["kinds"]:
        check = kind.get("representative_check") or {}
        lines.append(f"### `{kind['id']}`")
        lines.append("")
        lines.append(kind["description"])
        lines.append("")
        lines.append(
            f"- Representative: `{kind['representative_fixture']}` on "
            f"`{kind['representative_installer']}` (status="
            f"{check.get('status', 'unknown')})"
        )
        representative = by_fixture.get(kind["representative_fixture"], {}).get(
            kind["representative_installer"]
        )
        if representative is not None:
            lines.append(
                f"- Diff: {_diff_summary_text(representative.get('diff'))}"
            )
            changed_scripts = [
                item
                for item in (representative.get("diff") or {}).get("changed", [])
                if item.get("fresh", {}).get("text") is not None
            ]
            for item in changed_scripts[:2]:
                lines.append(
                    f"- Changed file `{_display_path(item['path'])}`: fresh={item['fresh']['text']!r}, "
                    f"incremental={item['incremental']['text']!r}"
                )
        lines.append(f"- Prior-art status: `{kind['status']}`; references: " + ", ".join(kind["references"]))
        lines.append(f"- Notes: {kind['notes']}")
        lines.append("")

    if matrix is not None:
        msum = matrix["summary"]
        mcrit = matrix["criteria"]
        kill = msum["kill_criterion"]
        lines.extend(
            [
                "## Collision-bearing transition matrix",
                "",
                "| Metric | Value |",
                "|---|---:|",
                f"| Synthetic collision-bearing scenarios | {msum['scenarios']} |",
                f"| Installers | {', '.join(msum['installers'])} |",
                f"| Completed transitions | {msum['completed_transitions']} / {msum['expected_transitions']} |",
                f"| Collision-bearing transitions completed | {msum['collision_bearing_transitions']} |",
                f"| Equivalent transitions | {msum['equivalent_transitions']} |",
                f"| Transition failures | {msum['transition_failures']} |",
                f"| Harness errors | {msum['harness_errors']} |",
                f"| Kill criterion evaluated (>=100 collision-bearing) | {_bool(kill['evaluated'])} |",
                f"| Kill criterion triggered (all preserved equivalence) | {_bool(kill['triggered'])} |",
                f"| Matrix criteria success | {_bool(mcrit['success'])} |",
                "",
                "| Installer | Equivalent | Transition failures | Harness errors |",
                "|---|---:|---:|---:|",
            ]
        )
        for name in msum["installers"]:
            stats = msum["by_installer"][name]
            lines.append(
                f"| `{name}` | {stats['equivalent']} | {stats['transition_failure']} | "
                f"{stats['harness_error']} |"
            )
        lines.extend(
            [
                "",
                "| Template | Equivalent | Transition failures | Harness errors |",
                "|---|---:|---:|---:|",
            ]
        )
        for template, stats in msum["by_template"].items():
            lines.append(
                f"| `{template}` | {stats['equivalent']} | {stats['transition_failure']} | "
                f"{stats['harness_error']} |"
            )
        lines.extend(["", f"Kill criterion: {kill['note']}", ""])

    lines.extend(
        [
            "## Honest notes and limitations",
            "",
            "- All four curated failure kinds reproduce public prior-art reports: pip #4625/#4670 for shared file/script ownership, uv #15357/#17645 for shared file deletion, pip #14482 for the U+2028 RECORD split, and pip #13873/#14050 for phantom RECORD rows. No undocumented novelty is claimed.",
            "- The two data/script collision kinds affect both uv and pip; the two RECORD-parsing kinds affect pip only on the pinned versions. Real PyJWT + legacy jwt reproduces the data-file collision; real PyJWT 1.7.1 -> 2.15.1 and OpenCV Python -> headless variant switches are clean controls.",
            "- Snapshots compare files, modes, symlinks, directories and text previews after excluding `__pycache__`/`*.pyc` bytecode caches. Fresh and incremental snapshots use the exact same virtualenv path, so shebangs and installer-written paths are directly comparable.",
            "- pip has no declarative sync command; its incremental transition is defined here as uninstall packages removed from the lock, then `pip install -r` the new lock with pinned packages. uv uses `uv pip sync`.",
            "- All failures use synthetic wheels (and small PyJWT wheels) with no model weights, paid APIs, GPUs, or secrets. No upstream issues or PRs were filed automatically; artifacts are for human review.",
            "",
            "## Evidence files",
            "",
            "- [`corpus.json`](corpus.json) — fixture manifests, wheel contents/hashes, lock A/B pins, real-wheel URLs/SHA-256",
            "- [`results.json`](results.json) — per-fixture/installer statuses, canonical diffs, sanitized commands, criteria, environment",
            "- [`failure-kinds.json`](failure-kinds.json) — failure-kind manifest, prior-art references, verification and representative checks",
            "- [`matrix.json`](matrix.json) — collision-bearing transition matrix and kill-criterion evaluation",
            "- [`summary.csv`](summary.csv) — one row per fixture × installer transition",
            "- [`findings.md`](findings.md) — narrative findings, prior art, minimized reproducers, limitations",
            "",
        ]
    )
    return "\n".join(lines)


def export_reports(
    suite: dict[str, Any],
    output_dir: Path | str,
    *,
    matrix: dict[str, Any] | None = None,
) -> None:
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    write_json(target / "corpus.json", suite["corpus"])
    write_json(target / "results.json", suite["results"])
    write_json(target / "failure-kinds.json", suite["failure_kinds"])
    if matrix is not None:
        write_json(target / "matrix.json", matrix)
    write_summary_csv(suite, target / "summary.csv")
    (target / "summary.md").write_text(
        format_summary_markdown(suite, matrix=matrix), encoding="utf-8"
    )
