"""Canonical virtualenv snapshots and fresh-vs-incremental diffs."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

IGNORED_DIR_NAMES = {"__pycache__"}
IGNORED_FILE_SUFFIXES = (".pyc",)
TEXT_PREVIEW_LIMIT = 4000


def _read_text_preview(data: bytes) -> str | None:
    if len(data) > TEXT_PREVIEW_LIMIT or b"\x00" in data[:512]:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def file_entry(
    path: Path, data: bytes, *, venv_root: Path | None = None
) -> dict[str, Any]:
    preview = _read_text_preview(data)
    if preview is not None and venv_root is not None:
        # Generated launchers embed the virtualenv shebang; normalize only the
        # display preview so checked-in reports do not leak machine paths.
        preview = preview.replace(str(venv_root), "<VENV>")
        preview = preview.replace(str(venv_root.resolve()), "<VENV>")
    return {
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "mode": oct(path.stat().st_mode & 0o777),
        "text": preview,
    }


def snapshot_venv(venv: Path | str) -> dict[str, Any]:
    """Inventory files, symlinks, and directories under ``venv``.

    Bytecode caches (``__pycache__`` / ``*.pyc``) are excluded because installer
    timestamps and interpreter patch versions change their bytes without
    changing installed ownership. Everything else is compared byte-for-byte.
    The same virtualenv path is used for fresh and incremental snapshots so
    shebangs and absolute paths are directly comparable.
    """

    root = Path(venv)
    files: dict[str, dict[str, Any]] = {}
    links: dict[str, str] = {}
    dirs: list[str] = []
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        current_path = Path(current)
        rel_current = current_path.relative_to(root).as_posix()
        if rel_current != ".":
            dirs.append(rel_current)
        for dirname in list(dirnames):
            if dirname in IGNORED_DIR_NAMES:
                dirnames.remove(dirname)
                continue
            candidate = current_path / dirname
            if candidate.is_symlink():
                links[candidate.relative_to(root).as_posix()] = os.readlink(candidate)
                dirnames.remove(dirname)
        for filename in filenames:
            if filename.endswith(IGNORED_FILE_SUFFIXES):
                continue
            candidate = current_path / filename
            rel = candidate.relative_to(root).as_posix()
            if candidate.is_symlink():
                links[rel] = os.readlink(candidate)
            elif candidate.is_file():
                files[rel] = file_entry(candidate, candidate.read_bytes(), venv_root=root)

    digest = hashlib.sha256()
    for path in sorted(files):
        item = files[path]
        digest.update(
            f"F\t{path}\t{item['mode']}\t{item['sha256']}\n".encode("utf-8")
        )
    for path in sorted(links):
        digest.update(f"L\t{path}\t{links[path]}\n".encode("utf-8"))
    for path in sorted(dirs):
        digest.update(f"D\t{path}\n".encode("utf-8"))
    return {
        "files": files,
        "links": links,
        "dirs": sorted(dirs),
        "counts": {
            "files": len(files),
            "symlinks": len(links),
            "directories": len(dirs),
        },
        "digest": digest.hexdigest(),
    }


def snapshot_summary(snapshot: dict[str, Any]) -> dict[str, Any]:
    return {"counts": dict(snapshot["counts"]), "digest": snapshot["digest"]}


def _compact_file(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "size": item["size"],
        "sha256": item["sha256"],
        "mode": item["mode"],
        "text": item["text"],
    }


def diff_snapshots(fresh: dict[str, Any], incremental: dict[str, Any]) -> dict[str, Any]:
    fresh_files = fresh["files"]
    inc_files = incremental["files"]
    fresh_links = fresh["links"]
    inc_links = incremental["links"]
    fresh_dirs = set(fresh["dirs"])
    inc_dirs = set(incremental["dirs"])

    only_fresh = [
        {"path": path, **_compact_file(fresh_files[path])}
        for path in sorted(set(fresh_files) - set(inc_files))
    ]
    only_incremental = [
        {"path": path, **_compact_file(inc_files[path])}
        for path in sorted(set(inc_files) - set(fresh_files))
    ]
    changed = []
    for path in sorted(set(fresh_files) & set(inc_files)):
        left = fresh_files[path]
        right = inc_files[path]
        if left["sha256"] != right["sha256"] or left["mode"] != right["mode"]:
            changed.append(
                {
                    "path": path,
                    "fresh": _compact_file(left),
                    "incremental": _compact_file(right),
                }
            )
    links_only_fresh = sorted(set(fresh_links) - set(inc_links))
    links_only_incremental = sorted(set(inc_links) - set(fresh_links))
    links_changed = [
        {"path": path, "fresh": fresh_links[path], "incremental": inc_links[path]}
        for path in sorted(set(fresh_links) & set(inc_links))
        if fresh_links[path] != inc_links[path]
    ]
    dirs_only_fresh = sorted(fresh_dirs - inc_dirs)
    dirs_only_incremental = sorted(inc_dirs - fresh_dirs)
    counts = {
        "only_fresh": len(only_fresh),
        "only_incremental": len(only_incremental),
        "changed": len(changed),
        "links_only_fresh": len(links_only_fresh),
        "links_only_incremental": len(links_only_incremental),
        "links_changed": len(links_changed),
        "dirs_only_fresh": len(dirs_only_fresh),
        "dirs_only_incremental": len(dirs_only_incremental),
    }
    is_equivalent = all(value == 0 for value in counts.values())
    return {
        "is_equivalent": is_equivalent,
        "counts": counts,
        "only_fresh": only_fresh,
        "only_incremental": only_incremental,
        "changed": changed,
        "links_only_fresh": links_only_fresh,
        "links_only_incremental": links_only_incremental,
        "links_changed": links_changed,
        "dirs_only_fresh": dirs_only_fresh,
        "dirs_only_incremental": dirs_only_incremental,
    }


def compact_diff(diff: dict[str, Any]) -> dict[str, Any]:
    """Path-level summary for matrix/checkpoint rows."""

    return {
        "is_equivalent": diff["is_equivalent"],
        "counts": dict(diff["counts"]),
        "only_fresh": [item["path"] for item in diff["only_fresh"]],
        "only_incremental": [item["path"] for item in diff["only_incremental"]],
        "changed": [item["path"] for item in diff["changed"]],
        "links_only_fresh": list(diff["links_only_fresh"]),
        "links_only_incremental": list(diff["links_only_incremental"]),
        "links_changed": [item["path"] for item in diff["links_changed"]],
        "dirs_only_fresh": list(diff["dirs_only_fresh"]),
        "dirs_only_incremental": list(diff["dirs_only_incremental"]),
    }


def diff_paths(diff: dict[str, Any]) -> dict[str, list[str]]:
    return {
        "only_fresh": [item["path"] for item in diff["only_fresh"]],
        "only_incremental": [item["path"] for item in diff["only_incremental"]],
        "changed": [item["path"] for item in diff["changed"]],
    }


def diff_to_json(diff: dict[str, Any]) -> str:
    return json.dumps(compact_diff(diff), ensure_ascii=False, sort_keys=True)
