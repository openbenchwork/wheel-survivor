"""Pinned versions and reproducibility constants for the snapshot."""

from __future__ import annotations

PROJECT_NAME = "wheel-survivor"
PACKAGE_VERSION = "0.1.0"

SNAPSHOT_DATE = "2026-12-27"
PYTHON_MINOR = "3.12"
UV_VERSION = "0.11.32"
PIP_VERSION = "26.3.1"
# Keep uv's `venv --seed` resolution anchored to the snapshot date so a future
# seed-package release cannot silently change the checked-in results.
UV_EXCLUDE_NEWER = "2026-12-27T00:00:00Z"

REAL_WHEELHOUSE_SUBPATH = "real-wheelhouse"
UV_CACHE_SUBPATH = "uv-cache"
