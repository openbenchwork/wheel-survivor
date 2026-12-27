from __future__ import annotations

import json
from pathlib import Path

from wheel_survivor.snapshot import (
    compact_diff,
    diff_paths,
    diff_snapshots,
    diff_to_json,
    snapshot_summary,
    snapshot_venv,
)


def _write(path: Path, text: str, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if mode is not None:
        path.chmod(mode)


def test_snapshot_counts_ignores_bytecode_and_links(tmp_path):
    root = tmp_path / "venv"
    _write(root / "bin" / "tool", f"#!{root}/bin/python\nprint('x')\n")
    _write(root / "lib" / "site-packages" / "pkg" / "__init__.py", "X = 1\n")
    _write(root / "lib" / "site-packages" / "pkg" / "__pycache__" / "x.pyc", "junk")
    _write(root / "lib" / "site-packages" / "pkg" / "other.pyc", "\0junk")
    (root / "bin" / "python").symlink_to("/usr/bin/python3.12")
    (root / "lib64").symlink_to("lib")
    snapshot = snapshot_venv(root)
    assert "bin/tool" in snapshot["files"]
    assert "lib/site-packages/pkg/__init__.py" in snapshot["files"]
    assert not any("__pycache__" in path for path in snapshot["files"])
    assert not any(path.endswith(".pyc") for path in snapshot["files"])
    assert snapshot["links"]["bin/python"] == "/usr/bin/python3.12"
    assert snapshot["links"]["lib64"] == "lib"
    assert "bin" in snapshot["dirs"]
    # Display preview normalizes the venv path in generated shebangs.
    preview = snapshot["files"]["bin/tool"]["text"]
    assert preview is not None
    assert str(root) not in preview
    assert preview.startswith("#!<VENV>/bin/python")
    assert snapshot_summary(snapshot)["digest"] == snapshot["digest"]


def test_identical_venvs_are_equivalent(tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    for root in (a, b):
        _write(root / "bin" / "run", "#!/bin/sh\necho ok\n", 0o755)
        _write(root / "lib" / "site-packages" / "x.txt", "same\n")
        (root / "lib64").symlink_to("lib")
        _write(root / "lib" / "__pycache__" / "x.pyc", "ignored")
    diff = diff_snapshots(snapshot_venv(a), snapshot_venv(b))
    assert diff["is_equivalent"] is True
    assert all(value == 0 for value in diff["counts"].values())
    assert compact_diff(diff)["is_equivalent"] is True
    assert diff_paths(diff) == {"only_fresh": [], "only_incremental": [], "changed": []}
    assert json.loads(diff_to_json(diff))["is_equivalent"] is True


def test_diff_reports_only_fresh_incremental_changed_links_modes_and_dirs(tmp_path):
    fresh = tmp_path / "fresh"
    inc = tmp_path / "inc"
    _write(fresh / "bin" / "only-fresh", "fresh\n")
    _write(inc / "bin" / "only-inc", "inc\n")
    _write(fresh / "lib" / "changed.txt", "fresh-content\n")
    _write(inc / "lib" / "changed.txt", "inc-content\n")
    _write(fresh / "lib" / "mode.txt", "same\n", 0o644)
    _write(inc / "lib" / "mode.txt", "same\n", 0o755)
    (fresh / "empty-fresh").mkdir()
    (fresh / "link").symlink_to("target-fresh")
    (inc / "link").symlink_to("target-inc")
    (fresh / "onlylink").symlink_to("x")
    (inc / "otherlink").symlink_to("y")
    diff = diff_snapshots(snapshot_venv(fresh), snapshot_venv(inc))
    assert diff["is_equivalent"] is False
    assert [item["path"] for item in diff["only_fresh"]] == ["bin/only-fresh"]
    assert [item["path"] for item in diff["only_incremental"]] == ["bin/only-inc"]
    changed = {item["path"]: item for item in diff["changed"]}
    assert changed["lib/changed.txt"]["fresh"]["text"] == "fresh-content\n"
    assert changed["lib/changed.txt"]["incremental"]["text"] == "inc-content\n"
    assert "lib/mode.txt" in changed
    assert diff["links_only_fresh"] == ["onlylink"]
    assert diff["links_only_incremental"] == ["otherlink"]
    assert [item["path"] for item in diff["links_changed"]] == ["link"]
    assert "empty-fresh" in diff["dirs_only_fresh"]
    assert diff["counts"]["only_fresh"] == 1
    assert diff["counts"]["changed"] == 2
    compact = compact_diff(diff)
    assert compact["only_fresh"] == ["bin/only-fresh"]
    assert compact["links_changed"] == ["link"]


def test_empty_venv_snapshot(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    snap = snapshot_venv(root)
    assert snap["counts"] == {"files": 0, "symlinks": 0, "directories": 0}
    assert snap["digest"]
    other = tmp_path / "other"
    other.mkdir()
    assert diff_snapshots(snap, snapshot_venv(other))["is_equivalent"] is True
