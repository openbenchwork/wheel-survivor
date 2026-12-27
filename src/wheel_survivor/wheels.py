"""Deterministic synthetic wheel construction and lockfile helpers."""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Iterable, Mapping, Sequence

WHEEL_EPOCH = (1980, 1, 1, 0, 0, 0)
DATA_SCRIPTS_RE = re.compile(r"^[^/]+-\d[^/]*\.data/scripts/(.+)$")
DATA_PURELIB_RE = re.compile(r"^[^/]+-\d[^/]*\.data/purelib/(.+)$")


def normalize_dist_name(name: str) -> str:
    """PEP 503-ish normalization used for wheel file and dist-info names."""

    return re.sub(r"[-_.]+", "_", name).lower()


def record_hash(data: bytes) -> str:
    digest = hashlib.sha256(data).digest()
    return "sha256=" + base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _to_bytes(value: str | bytes) -> bytes:
    return value.encode("utf-8") if isinstance(value, str) else bytes(value)


@dataclass(frozen=True)
class WheelSpec:
    """One deterministic synthetic wheel.

    ``files`` are wheel-archive paths (relative, POSIX), ``entry_points`` are
    console script ``name -> module:callable`` mappings and
    ``record_extra_rows`` are raw extra RECORD lines (used to exercise
    malformed/phantom RECORD handling).
    """

    name: str
    version: str
    files: tuple[tuple[str, bytes], ...] = ()
    entry_points: tuple[tuple[str, str], ...] = ()
    record_extra_rows: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.name or not self.version:
            raise ValueError("wheel name and version are required")
        if not self.files and not self.entry_points:
            raise ValueError(f"{self.name} {self.version}: wheel has no files or entry points")
        seen: set[str] = set()
        for path, _data in self.files:
            if not path or path.startswith("/") or "\\" in path:
                raise ValueError(f"invalid wheel path {path!r}")
            if ".." in PurePosixPath(path).parts:
                raise ValueError(f"wheel path traversal not allowed: {path!r}")
            if path in seen:
                raise ValueError(f"duplicate wheel path {path!r}")
            seen.add(path)
        for script_name, target in self.entry_points:
            if "/" in script_name or not script_name or "=" in script_name:
                raise ValueError(f"invalid console script name {script_name!r}")
            if ":" not in target:
                raise ValueError(f"invalid entry point target {target!r}")
        for extra_row in self.record_extra_rows:
            if "\n" in extra_row or "\r" in extra_row:
                raise ValueError("record_extra_rows must be single lines")

    @property
    def dist_info(self) -> str:
        return f"{normalize_dist_name(self.name)}-{self.version}.dist-info"

    @property
    def filename(self) -> str:
        return f"{normalize_dist_name(self.name)}-{self.version}-py3-none-any.whl"

    @property
    def file_map(self) -> dict[str, bytes]:
        return dict(self.files)

    def destinations(self) -> dict[str, str]:
        """Installed path (relative to site-packages/venv) -> source kind."""

        result: dict[str, str] = {}
        for path, _data in self.files:
            scripts = DATA_SCRIPTS_RE.match(path)
            if scripts:
                result[f"bin/{scripts.group(1)}"] = "data-script"
                continue
            purelib = DATA_PURELIB_RE.match(path)
            if purelib:
                result[purelib.group(1)] = "data-purelib"
                continue
            result[path] = "wheel-file"
        for script_name, _target in self.entry_points:
            result[f"bin/{script_name}"] = "console-script"
        return result

    def to_dict(self) -> dict[str, object]:
        wheel_bytes = wheel_file_bytes(self)
        files = []
        for path, data in self.files:
            files.append(
                {
                    "path": path,
                    "size": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "text": data.decode("utf-8") if _is_text(data) else None,
                }
            )
        return {
            "name": self.name,
            "version": self.version,
            "filename": self.filename,
            "sha256": hashlib.sha256(wheel_bytes).hexdigest(),
            "size": len(wheel_bytes),
            "entry_points": dict(self.entry_points),
            "record_extra_rows": list(self.record_extra_rows),
            "files": files,
            "destinations": self.destinations(),
        }


def make_wheel_spec(
    name: str,
    version: str,
    files: Mapping[str, str | bytes],
    *,
    entry_points: Mapping[str, str] | None = None,
    record_extra_rows: Sequence[str] | None = None,
) -> WheelSpec:
    sorted_files = tuple(
        (path, _to_bytes(files[path])) for path in sorted(files)
    )
    eps = tuple(entry_points.items()) if entry_points else ()
    extras = tuple(record_extra_rows) if record_extra_rows else ()
    return WheelSpec(
        name=name,
        version=version,
        files=sorted_files,
        entry_points=eps,
        record_extra_rows=extras,
    )


def _metadata_bytes(spec: WheelSpec) -> bytes:
    lines = [
        "Metadata-Version: 2.1",
        f"Name: {spec.name}",
        f"Version: {spec.version}",
        "Summary: wheel-survivor synthetic fixture",
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _wheel_metadata_bytes(spec: WheelSpec) -> bytes:
    del spec
    return (
        "Wheel-Version: 1.0\n"
        "Generator: wheel-survivor-synthetic\n"
        "Root-Is-Purelib: true\n"
        "Tag: py3-none-any\n"
    ).encode("utf-8")


def _entry_points_bytes(spec: WheelSpec) -> bytes:
    lines = ["[console_scripts]"]
    for script_name, target in spec.entry_points:
        lines.append(f"{script_name} = {target}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def wheel_archive_entries(spec: WheelSpec) -> dict[str, bytes]:
    """Return all archive members including computed METADATA/WHEEL/RECORD."""

    entries: dict[str, bytes] = {path: data for path, data in spec.files}
    entries[f"{spec.dist_info}/METADATA"] = _metadata_bytes(spec)
    entries[f"{spec.dist_info}/WHEEL"] = _wheel_metadata_bytes(spec)
    if spec.entry_points:
        entries[f"{spec.dist_info}/entry_points.txt"] = _entry_points_bytes(spec)
    record_path = f"{spec.dist_info}/RECORD"
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    for path in sorted(entries):
        data = entries[path]
        writer.writerow([path, record_hash(data), str(len(data))])
    for extra_row in spec.record_extra_rows:
        # Raw line intentionally preserved (used for phantom RECORD rows).
        if "\n" in extra_row or "\r" in extra_row:
            raise ValueError("record_extra_rows must be single lines")
        buffer.write(extra_row + ("\n" if not extra_row.endswith("\n") else ""))
    writer.writerow([record_path, "", ""])
    entries[record_path] = buffer.getvalue().encode("utf-8")
    return entries


def wheel_file_bytes(spec: WheelSpec) -> bytes:
    entries = wheel_archive_entries(spec)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(entries):
            info = zipfile.ZipInfo(path, date_time=WHEEL_EPOCH)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, entries[path])
    return out.getvalue()


def build_wheel(wheelhouse: Path | str, spec: WheelSpec) -> Path:
    target_dir = Path(wheelhouse)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / spec.filename
    data = wheel_file_bytes(spec)
    if not target.exists() or target.read_bytes() != data:
        target.write_bytes(data)
    return target


def write_lock(path: Path | str, pins: Sequence[tuple[str, str]]) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    seen: set[str] = set()
    for name, version in pins:
        key = normalize_dist_name(name)
        if key in seen:
            raise ValueError(f"duplicate pin for {name}")
        seen.add(key)
        lines.append(f"{name}=={version}\n")
    target.write_text("".join(lines), encoding="utf-8")
    return target


def read_lock(path: Path | str) -> dict[str, str]:
    pins: dict[str, str] = {}
    for raw_line in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "==" not in line:
            raise ValueError(f"invalid lock line: {raw_line!r}")
        name, version = line.split("==", 1)
        pins[name.strip()] = version.strip()
    return pins


def _is_text(data: bytes) -> bool:
    if len(data) > 4000 or b"\x00" in data[:512]:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def pin_names(pins: Iterable[tuple[str, str]]) -> list[str]:
    return [name for name, _version in pins]
