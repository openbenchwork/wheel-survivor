#!/usr/bin/env python3
"""Download pinned real-world wheels for optional real-wheel fixtures."""

from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

from wheel_survivor.real_wheels import REAL_WHEELS

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "wheel-survivor"})
    try:
        with urllib.request.urlopen(request, timeout=300) as response, tmp.open("wb") as handle:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
        tmp.replace(target)
    finally:
        if tmp.exists():
            tmp.unlink()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--all",
        action="store_true",
        help="Download both small and large (OpenCV/numpy) real wheels (default: small only).",
    )
    parser.add_argument(
        "--dest",
        default=str(PROJECT_ROOT / ".runtime" / "real-wheelhouse"),
        help="Wheelhouse destination directory.",
    )
    args = parser.parse_args(argv)
    dest = Path(args.dest)
    dest.mkdir(parents=True, exist_ok=True)
    selected = [wheel for wheel in REAL_WHEELS if args.all or wheel.tier == "small"]
    failed = 0
    for wheel in selected:
        target = dest / wheel.filename
        if target.is_file() and sha256_file(target) == wheel.sha256:
            print(f"ok (cached) {wheel.filename}")
            continue
        print(f"downloading {wheel.filename} ({wheel.size / 1e6:.1f} MB)")
        try:
            download(wheel.url, target)
        except Exception as exc:
            print(f"error downloading {wheel.filename}: {exc}", file=sys.stderr)
            failed += 1
            continue
        actual = sha256_file(target)
        if actual != wheel.sha256:
            print(
                f"error sha256 mismatch for {wheel.filename}: expected {wheel.sha256}, got {actual}",
                file=sys.stderr,
            )
            target.unlink(missing_ok=True)
            failed += 1
            continue
        print(f"ok {wheel.filename}")
    if failed:
        return 1
    print(f"real wheelhouse ready: {dest} ({len(selected)} wheels)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
