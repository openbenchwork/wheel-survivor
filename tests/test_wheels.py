from __future__ import annotations

import base64
import csv
import hashlib
import io
import zipfile

import pytest

from wheel_survivor.wheels import (
    WheelSpec,
    build_wheel,
    make_wheel_spec,
    normalize_dist_name,
    read_lock,
    record_hash,
    wheel_archive_entries,
    wheel_file_bytes,
    write_lock,
)


def _spec() -> WheelSpec:
    return make_wheel_spec(
        "Sample-Pkg",
        "1.2.3",
        {
            "sample/__init__.py": "VALUE = 1\n",
            "sample-1.2.3.data/scripts/demo-tool": "#!/bin/sh\necho hi\n",
            "sample-1.2.3.data/purelib/extra.txt": "extra\n",
        },
        entry_points={"sample-cli": "sample:main"},
    )


def test_normalize_name_and_record_hash():
    assert normalize_dist_name("Sample-Pkg") == "sample_pkg"
    assert normalize_dist_name("a.b-c__d") == "a_b_c_d"
    data = b"hello"
    expected = "sha256=" + base64.urlsafe_b64encode(
        hashlib.sha256(data).digest()
    ).rstrip(b"=").decode()
    assert record_hash(data) == expected
    assert "=" not in record_hash(data).split("=", 1)[1]


def test_wheel_bytes_are_deterministic_and_valid_zip():
    spec = _spec()
    first = wheel_file_bytes(spec)
    second = wheel_file_bytes(spec)
    assert first == second
    assert spec.filename == "sample_pkg-1.2.3-py3-none-any.whl"
    with zipfile.ZipFile(io.BytesIO(first)) as archive:
        names = sorted(archive.namelist())
        assert "sample/__init__.py" in names
        assert "sample_pkg-1.2.3.dist-info/METADATA" in names
        assert "sample_pkg-1.2.3.dist-info/WHEEL" in names
        assert "sample_pkg-1.2.3.dist-info/entry_points.txt" in names
        assert "sample_pkg-1.2.3.dist-info/RECORD" in names
        metadata = archive.read("sample_pkg-1.2.3.dist-info/METADATA").decode()
        assert "Name: Sample-Pkg\n" in metadata
        assert "Version: 1.2.3\n" in metadata
        wheel = archive.read("sample_pkg-1.2.3.dist-info/WHEEL").decode()
        assert "Tag: py3-none-any" in wheel
        eps = archive.read("sample_pkg-1.2.3.dist-info/entry_points.txt").decode()
        assert "[console_scripts]\nsample-cli = sample:main\n" == eps
        record_text = archive.read("sample_pkg-1.2.3.dist-info/RECORD").decode()
        rows = list(csv.reader(record_text.splitlines()))
        by_path = {row[0]: row[1:] for row in rows}
        assert by_path["sample_pkg-1.2.3.dist-info/RECORD"] == ["", ""]
        for path, digest, size in rows:
            if path.endswith("/RECORD"):
                continue
            data = archive.read(path)
            assert digest == record_hash(data), path
            assert int(size) == len(data)


def test_wheel_destinations_and_manifest():
    spec = _spec()
    destinations = spec.destinations()
    assert destinations["sample/__init__.py"] == "wheel-file"
    assert destinations["bin/demo-tool"] == "data-script"
    assert destinations["extra.txt"] == "data-purelib"
    assert destinations["bin/sample-cli"] == "console-script"
    manifest = spec.to_dict()
    assert manifest["filename"] == spec.filename
    assert len(manifest["files"]) == 3
    assert manifest["entry_points"] == {"sample-cli": "sample:main"}
    assert any(item["path"].endswith("__init__.py") for item in manifest["files"])


def test_malformed_record_extra_rows_and_unicode_paths():
    spec = make_wheel_spec(
        "weird",
        "1.0",
        {"pkg/a\u2028b.txt": "old\n"},
        record_extra_rows=("victim.txt,,",),
    )
    entries = wheel_archive_entries(spec)
    record = entries["weird-1.0.dist-info/RECORD"].decode()
    assert "victim.txt,," in record
    assert "pkg/a\u2028b.txt" in record
    # The raw U+2028 remains inside a single physical line of RECORD.
    physical_lines = record.split("\n")
    assert any("pkg/a\u2028b.txt" in line for line in physical_lines)
    assert any(line == "victim.txt,," for line in physical_lines)


def test_wheel_spec_validation_and_build(tmp_path):
    with pytest.raises(ValueError):
        WheelSpec("", "1.0", (("a/file.py", b"x"),))
    with pytest.raises(ValueError):
        WheelSpec("pkg", "1.0", ())
    with pytest.raises(ValueError):
        WheelSpec("pkg", "1.0", (("/abs.py", b"x"),))
    with pytest.raises(ValueError):
        WheelSpec("pkg", "1.0", (("a.py", b"x"), ("a.py", b"y")))
    with pytest.raises(ValueError):
        WheelSpec("pkg", "1.0", (("a.py", b"x"),), entry_points=(("bad/name", "a:b"),))
    with pytest.raises(ValueError):
        WheelSpec("pkg", "1.0", (("a.py", b"x"),), entry_points=(("ok", "no_colon"),))
    with pytest.raises(ValueError):
        make_wheel_spec("pkg", "1.0", {"a.py": "x"}, record_extra_rows=("bad\nline",))
    spec = _spec()
    path = build_wheel(tmp_path, spec)
    assert path == tmp_path / spec.filename
    assert path.read_bytes() == wheel_file_bytes(spec)
    # Calling again keeps the same deterministic bytes.
    build_wheel(tmp_path, spec)
    assert path.read_bytes() == wheel_file_bytes(spec)


def test_lock_write_read_and_validation(tmp_path):
    lock = tmp_path / "lock.txt"
    write_lock(lock, [("PyJWT", "2.15.1"), ("jwt", "1.4.0")])
    assert lock.read_text() == "PyJWT==2.15.1\njwt==1.4.0\n"
    assert read_lock(lock) == {"PyJWT": "2.15.1", "jwt": "1.4.0"}
    with pytest.raises(ValueError):
        write_lock(lock, [("foo-bar", "1.0"), ("foo_bar", "2.0")])
    bad = tmp_path / "bad.txt"
    bad.write_text("not a pin\n")
    with pytest.raises(ValueError):
        read_lock(bad)
    empty = tmp_path / "empty.txt"
    empty.write_text("# comment\n\n")
    assert read_lock(empty) == {}
