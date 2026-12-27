"""Evaluate one lock transition on a real installer in an isolated virtualenv."""

from __future__ import annotations

import hashlib
import platform
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from . import __version__
from .fixtures import Fixture
from .installers import BaseInstaller
from .real_wheels import (
    REAL_WHEELS_BY_FILENAME,
    missing_real_wheels,
    real_wheelhouse,
)
from .snapshot import diff_snapshots, snapshot_summary, snapshot_venv
from .versions import (
    PIP_VERSION,
    PROJECT_NAME,
    UV_VERSION,
)
from .wheels import build_wheel, write_lock

INSTALLERS = ("uv", "pip")


class AssetError(RuntimeError):
    """Fixture wheels/locks could not be prepared."""


@dataclass(frozen=True)
class FixtureAssets:
    fixture_id: str
    wheelhouse: Path
    lock_a: Path
    lock_b: Path


def _cpu_model() -> str | None:
    try:
        text = Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        if line.lower().startswith("model name") and ":" in line:
            return line.split(":", 1)[1].strip()
    return None


class SuiteRunner:
    """Owns installer drivers, pinned cache, and per-transition venvs."""

    def __init__(
        self,
        *,
        runtime_dir: Path | str = ".runtime",
        real_wheelhouse_path: Path | str | None = None,
        keep_work: bool = False,
        installers: Iterable[str] = INSTALLERS,
    ) -> None:
        from .installers import make_installer

        self.runtime_dir = Path(runtime_dir).resolve()
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.real_wheelhouse = (
            Path(real_wheelhouse_path).resolve()
            if real_wheelhouse_path is not None
            else real_wheelhouse(self.runtime_dir)
        )
        self.keep_work = keep_work
        self.installer_names = tuple(installers)
        self.installers: dict[str, BaseInstaller] = {
            name: make_installer(name, self.runtime_dir) for name in self.installer_names
        }
        self._verified_real: set[str] = set()

    def environment(self) -> dict[str, Any]:
        detected = {
            name: installer.detected_version
            for name, installer in self.installers.items()
        }
        return {
            "project": PROJECT_NAME,
            "version": __version__,
            "python": platform.python_version(),
            "python_requirement": "3.12",
            "platform": platform.platform(),
            "machine": platform.machine(),
            "cpu": _cpu_model(),
            "uv": {
                "pinned": UV_VERSION,
                "detected": detected.get("uv"),
                "available": self.installers.get("uv").available
                if "uv" in self.installers
                else False,
            },
            "pip": {
                "pinned": PIP_VERSION,
                "detected": detected.get("pip"),
                "available": self.installers.get("pip").available
                if "pip" in self.installers
                else False,
            },
            "venv_creator": "uv venv --seed --python 3.12",
            "allow_blocked_installers": [],
        }

    def close(self) -> None:
        return None

    def __enter__(self) -> "SuiteRunner":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def prepare_assets(self, fixture: Fixture) -> FixtureAssets:
        base = self.runtime_dir / "work" / "fixtures" / fixture.id
        base.mkdir(parents=True, exist_ok=True)
        if fixture.is_real:
            missing = missing_real_wheels(self.real_wheelhouse, fixture.real_wheels)
            if missing:
                raise AssetError(
                    f"missing real wheels for {fixture.id}: {', '.join(missing)}"
                )
            wheelhouse = self.real_wheelhouse
            for filename in fixture.real_wheels:
                if filename in self._verified_real:
                    continue
                expected = REAL_WHEELS_BY_FILENAME[filename]
                path = wheelhouse / filename
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                if digest != expected.sha256:
                    raise AssetError(
                        f"sha256 mismatch for {filename}: expected {expected.sha256}, got {digest}"
                    )
                self._verified_real.add(filename)
        else:
            wheelhouse = base / "wheelhouse"
            wheelhouse.mkdir(parents=True, exist_ok=True)
            for spec in fixture.wheels:
                build_wheel(wheelhouse, spec)
        lock_a = write_lock(base / "lockA.txt", fixture.lock_a)
        lock_b = write_lock(base / "lockB.txt", fixture.lock_b)
        return FixtureAssets(fixture.id, wheelhouse, lock_a, lock_b)

    def _sanitizer(self, venv: Path) -> list[tuple[str, str]]:
        pairs = [
            (str(venv), "<venv>"),
            (str(self.real_wheelhouse), "<real-wheelhouse>"),
            (str(self.runtime_dir), "<runtime>"),
        ]
        for installer in self.installers.values():
            if getattr(installer, "uv_bin", None):
                pairs.append((str(installer.uv_bin), "uv"))
        return sorted(
            [(old, new) for old, new in pairs if old],
            key=lambda item: len(item[0]),
            reverse=True,
        )

    @staticmethod
    def _clean_text(text: str, replacements: list[tuple[str, str]]) -> str:
        for old, new in replacements:
            text = text.replace(old, new)
        return text

    def _sanitize_record(
        self, record: dict[str, Any], replacements: list[tuple[str, str]]
    ) -> dict[str, Any]:
        argv = [self._clean_text(arg, replacements) for arg in record.get("argv", [])]
        return {
            **record,
            "argv": argv,
            "stdout": self._clean_text(record.get("stdout", ""), replacements),
            "stderr": self._clean_text(record.get("stderr", ""), replacements),
        }

    def _base_result(self, fixture: Fixture, installer_name: str) -> dict[str, Any]:
        installer = self.installers.get(installer_name)
        return {
            "fixture_id": fixture.id,
            "title": fixture.title,
            "tags": list(fixture.tags),
            "kind": "real" if fixture.is_real else "synthetic",
            "expected_failure_kind": fixture.expected_failure_for(installer_name),
            "installer": installer_name,
            "installer_pinned_version": installer.pinned_version if installer else None,
            "installer_detected_version": (
                installer.detected_version if installer else None
            ),
            "status": "harness_error",
            "fresh": None,
            "incremental": None,
            "diff": None,
            "commands": [],
            "harness_errors": [],
            "duration_s": 0.0,
        }

    def evaluate_transition(
        self,
        fixture: Fixture,
        installer_name: str,
        *,
        progress: Any | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        result = self._base_result(fixture, installer_name)
        venv = (
            self.runtime_dir
            / "work"
            / "venvs"
            / fixture.id
            / installer_name
            / "venv"
        )
        replacements = self._sanitizer(venv)
        raw_commands: list[dict[str, Any]] = []
        raw_errors: list[dict[str, Any]] = []
        started_installer = self.installers.get(installer_name)
        if started_installer is None:
            raw_errors.append(
                {
                    "stage": "setup",
                    "error": f"installer {installer_name!r} is not configured",
                }
            )
        elif not started_installer.available:
            raw_errors.append(
                {
                    "stage": "setup",
                    "error": (
                        f"{installer_name} is unavailable "
                        "(uv executable required to create seeded venvs)"
                    ),
                }
            )
        else:
            installer = started_installer
            try:
                assets = self.prepare_assets(fixture)
                # Fresh B
                installer.create_venv(venv, raw_commands, stage="fresh_create_venv")
                installer.initialize(
                    venv,
                    assets.wheelhouse,
                    assets.lock_b,
                    "fresh_install_b",
                    raw_commands,
                )
                fresh_snapshot = snapshot_venv(venv)
                # Incremental A -> B at the exact same venv path
                installer.create_venv(
                    venv, raw_commands, stage="incremental_create_venv"
                )
                installer.initialize(
                    venv,
                    assets.wheelhouse,
                    assets.lock_a,
                    "incremental_install_a",
                    raw_commands,
                )
                installer.transition(
                    venv,
                    assets.wheelhouse,
                    assets.lock_a,
                    assets.lock_b,
                    "incremental_sync_b",
                    raw_commands,
                )
                incremental_snapshot = snapshot_venv(venv)
                diff = diff_snapshots(fresh_snapshot, incremental_snapshot)
                result["fresh"] = snapshot_summary(fresh_snapshot)
                result["incremental"] = snapshot_summary(incremental_snapshot)
                result["diff"] = diff
                result["status"] = (
                    "equivalent" if diff["is_equivalent"] else "transition_failure"
                )
                result["installer_detected_version"] = installer.detected_version
            except AssetError as exc:
                raw_errors.append({"stage": "assets", "error": str(exc)})
            except Exception as exc:
                record = getattr(exc, "record", None)
                if isinstance(record, dict):
                    raw_commands.append(record)
                raw_errors.append(
                    {
                        "stage": record.get("stage") if isinstance(record, dict) else "transition",
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )
            finally:
                if not self.keep_work:
                    from .installers import remove_tree

                    remove_tree(venv)
        result["commands"] = [
            self._sanitize_record(record, replacements) for record in raw_commands
        ]
        result["harness_errors"] = [
            {
                "stage": item.get("stage"),
                "error": self._clean_text(str(item.get("error", "")), replacements),
            }
            for item in raw_errors
        ]
        result["duration_s"] = round(time.monotonic() - started, 3)
        if progress:
            progress(f"{fixture.id} [{installer_name}]: {result['status']}")
        return result
