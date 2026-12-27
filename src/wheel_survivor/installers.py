"""Installer drivers for uv pip sync and pip lock transitions."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import stat
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from .versions import PIP_VERSION, PYTHON_MINOR, UV_EXCLUDE_NEWER, UV_VERSION
from .wheels import read_lock

COMMAND_OUTPUT_LIMIT = 4000


class InstallerError(RuntimeError):
    """A setup/transition command failed or an installer is unavailable."""

    def __init__(self, message: str, record: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.record = record


@dataclass
class CommandRecord:
    stage: str
    argv: list[str]
    returncode: int
    stdout: str
    stderr: str
    duration_s: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "argv": list(self.argv),
            "returncode": self.returncode,
            "stdout": self.stdout[:COMMAND_OUTPUT_LIMIT],
            "stderr": self.stderr[:COMMAND_OUTPUT_LIMIT],
            "duration_s": round(self.duration_s, 3),
        }


def remove_tree(path: Path | str) -> None:
    target = Path(path)
    if not target.exists() and not target.is_symlink():
        return
    if target.is_symlink() or target.is_file():
        target.unlink(missing_ok=True)
        return

    def handle_error(func: Any, failed_path: str, exc: Any) -> None:
        del exc
        try:
            os.chmod(failed_path, stat.S_IRWXU)
            parent = os.path.dirname(failed_path)
            if parent:
                os.chmod(parent, stat.S_IRWXU)
            func(failed_path)
        except OSError:
            pass

    shutil.rmtree(target, onerror=handle_error)


def command_environment(runtime_dir: Path) -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "UV_CACHE_DIR": str(runtime_dir / "uv-cache"),
            "UV_EXCLUDE_NEWER": UV_EXCLUDE_NEWER,
            "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            "PIP_CONFIG_FILE": os.devnull,
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
    )
    return env


def _run_process(
    argv: Sequence[str],
    *,
    stage: str,
    env: dict[str, str],
    timeout: int = 300,
) -> CommandRecord:
    started = time.monotonic()
    try:
        completed = subprocess.run(
            list(argv),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        returncode = completed.returncode
        stdout = completed.stdout or ""
        stderr = completed.stderr or ""
    except FileNotFoundError as exc:
        returncode = 127
        stdout = ""
        stderr = f"executable not found: {exc}"
    except subprocess.TimeoutExpired as exc:
        returncode = 124
        stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        stderr = f"command timed out after {timeout}s"
    return CommandRecord(
        stage=stage,
        argv=list(argv),
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
        duration_s=time.monotonic() - started,
    )


class BaseInstaller:
    name = "base"
    pinned_version = ""

    def __init__(self, runtime_dir: Path | str) -> None:
        self.runtime_dir = Path(runtime_dir)
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.env = command_environment(self.runtime_dir)
        self.uv_bin = shutil.which("uv")
        self.detected_version: str | None = None

    @property
    def available(self) -> bool:
        return bool(self.uv_bin)

    def version_info(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "pinned_version": self.pinned_version,
            "detected_version": self.detected_version,
            "available": self.available,
        }

    def _execute(self, argv: Sequence[str], *, stage: str, env: dict[str, str] | None = None) -> CommandRecord:
        record = _run_process(argv, stage=stage, env=env or self.env)
        if record.returncode != 0:
            raise InstallerError(
                f"{self.name} command failed at {stage} rc={record.returncode}: "
                f"{record.stderr.strip()[:500]}",
                record.to_dict(),
            )
        return record

    def _make_venv(
        self, venv: Path, commands: list[dict[str, Any]], *, stage: str = "create_venv"
    ) -> None:
        if not self.uv_bin:
            raise InstallerError("uv executable not found (required to create seeded venvs)")
        remove_tree(venv)
        record = self._execute(
            [
                self.uv_bin,
                "venv",
                "--seed",
                "--python",
                PYTHON_MINOR,
                str(venv),
            ],
            stage=stage,
            env=self.env,
        )
        commands.append(record.to_dict())

    def create_venv(
        self, venv: Path, commands: list[dict[str, Any]], *, stage: str = "create_venv"
    ) -> None:
        self._make_venv(venv, commands, stage=stage)

    def initialize(
        self,
        venv: Path,
        wheelhouse: Path,
        lock_path: Path,
        stage: str,
        commands: list[dict[str, Any]],
    ) -> None:
        raise NotImplementedError

    def transition(
        self,
        venv: Path,
        wheelhouse: Path,
        lock_a: Path,
        lock_b: Path,
        stage: str,
        commands: list[dict[str, Any]],
    ) -> None:
        raise NotImplementedError


class UvInstaller(BaseInstaller):
    name = "uv"
    pinned_version = UV_VERSION

    def __init__(self, runtime_dir: Path | str) -> None:
        super().__init__(runtime_dir)
        self.detected_version = self._probe_version()

    def _probe_version(self) -> str | None:
        if not self.uv_bin:
            return None
        record = _run_process([self.uv_bin, "--version"], stage="probe_version", env=self.env)
        if record.returncode != 0:
            return None
        match = re.search(r"uv\s+(\S+)", record.stdout)
        return match.group(1) if match else record.stdout.strip() or None

    def _sync(
        self,
        venv: Path,
        wheelhouse: Path,
        lock_path: Path,
        stage: str,
        commands: list[dict[str, Any]],
    ) -> None:
        assert self.uv_bin is not None
        record = self._execute(
            [
                self.uv_bin,
                "pip",
                "sync",
                str(lock_path),
                "--no-index",
                "--find-links",
                str(wheelhouse),
                "--link-mode",
                "copy",
                "--python",
                str(venv / "bin" / "python"),
            ],
            stage=stage,
            env=self.env,
        )
        commands.append(record.to_dict())

    def initialize(self, venv, wheelhouse, lock_path, stage, commands) -> None:
        self._sync(venv, wheelhouse, lock_path, stage, commands)

    def transition(self, venv, wheelhouse, lock_a, lock_b, stage, commands) -> None:
        del lock_a
        self._sync(venv, wheelhouse, lock_b, stage, commands)


class PipInstaller(BaseInstaller):
    name = "pip"
    pinned_version = PIP_VERSION

    def __init__(self, runtime_dir: Path | str) -> None:
        super().__init__(runtime_dir)
        self._pip_probed = False

    @property
    def available(self) -> bool:
        return bool(self.uv_bin)

    def _probe_pip_version(self, venv: Path) -> str | None:
        if self._pip_probed:
            return self.detected_version
        self._pip_probed = True
        if not self.available:
            return None
        record = _run_process(
            [str(venv / "bin" / "python"), "-m", "pip", "--version"],
            stage="probe_pip_version",
            env=self.env,
        )
        if record.returncode == 0:
            tokens = record.stdout.split()
            self.detected_version = tokens[1] if len(tokens) > 1 else None
        return self.detected_version

    def create_venv(
        self, venv: Path, commands: list[dict[str, Any]], *, stage: str = "create_venv"
    ) -> None:
        self._make_venv(venv, commands, stage=stage)
        self._probe_pip_version(venv)

    def _pip(self, venv: Path, args: Sequence[str], *, stage: str, commands: list[dict[str, Any]]) -> None:
        python = str(venv / "bin" / "python")
        argv = [python, "-m", "pip", *args]
        record = self._execute(argv, stage=stage, env=self.env)
        commands.append(record.to_dict())

    def initialize(self, venv, wheelhouse, lock_path, stage, commands) -> None:
        self._pip(
            venv,
            [
                "install",
                "--disable-pip-version-check",
                "--no-input",
                "--no-index",
                "--find-links",
                str(wheelhouse),
                "--no-cache-dir",
                "--no-compile",
                "-r",
                str(lock_path),
            ],
            stage=stage,
            commands=commands,
        )

    def transition(self, venv, wheelhouse, lock_a, lock_b, stage, commands) -> None:
        pins_a = read_lock(lock_a)
        pins_b = read_lock(lock_b)
        removed = sorted(set(pins_a) - set(pins_b))
        if removed:
            self._pip(
                venv,
                [
                    "uninstall",
                    "-y",
                    "--disable-pip-version-check",
                    "--no-input",
                    *removed,
                ],
                stage=f"{stage}_uninstall_removed",
                commands=commands,
            )
        self.initialize(venv, wheelhouse, lock_b, stage, commands)


def make_installer(name: str, runtime_dir: Path | str) -> BaseInstaller:
    if name == "uv":
        return UvInstaller(runtime_dir)
    if name == "pip":
        return PipInstaller(runtime_dir)
    raise ValueError(f"unknown installer: {name}")


def redact_command(
    record: dict[str, Any],
    replacements: Sequence[tuple[str, str]],
) -> dict[str, Any]:
    """Replace machine-specific absolute paths in a command record."""

    def clean(text: str) -> str:
        for old, new in replacements:
            if old:
                text = text.replace(old, new)
        return text

    argv = [clean(arg) for arg in record.get("argv", [])]
    return {
        **record,
        "argv": argv,
        "stdout": clean(record.get("stdout", "")),
        "stderr": clean(record.get("stderr", "")),
    }


def command_line(record: dict[str, Any]) -> str:
    return " ".join(shlex.quote(item) for item in record.get("argv", []))
